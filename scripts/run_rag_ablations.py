"""RAG ablation study: which TRACE components matter?

Variants (same answer model, same prompt rules, same questions):
  B0  closed-book      - the LLM alone, no textbook
  B1  BM25             - keyword search, top-3 pages
  A1  Hybrid           - BM25 + dense (MiniLM) fused with RRF, top-3
  A2  Hybrid+Rerank    - A1 + cross-encoder rerank with relevance floor
  FULL TRACE           - A2 + PS-Evidence selector + neighbour expansion (the app's pipeline)
  EXT Textbook-only    - FULL retrieval, verbatim sentence extraction, no LLM
Metrics per variant:
  correct      - states the key facts in a written answer key (data/gold/eval_v2_rubric.json)
  support      - faithfulness gate: share of answer sentences backed by the retrieved pages
  declined     - share of out-of-syllabus questions politely refused (higher = safer)
  latency      - seconds per answer
Answers come from the configured engine (default: local Ollama phi3 - unlimited); the judge is a
larger hosted model (GROQ_API_KEY). Progress is checkpointed per question, so the run survives
free-tier daily limits: rerun (or let it wait) and it resumes.
Run: GROQ_API_KEY=... python scripts/run_rag_ablations.py
Writes data/research/ablations.json and reports/rag_ablations.md.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.modules["_asyncio"] = None  # Windows/Py3.13 torch+asyncio crash workaround (harmless elsewhere)
sys.path.insert(0, str(ROOT / "src"))
from trace_tutor.schema import Query  # noqa: E402
from trace_tutor.tutor import TRACETutor  # noqa: E402

JUDGE = "answer-key (data/gold/eval_v2_rubric.json)"
REFUSAL = re.compile(r"don't cover that|don't seem to cover|couldn't find the right textbook|no textbook pages", re.I)

from trace_tutor.generation import GenerationConfig, GroqGenerator  # noqa: E402

tutor = TRACETutor(config_path=str(ROOT / "configs/study.yaml"), bundles_path=str(ROOT / "data/bundles/corpus_all.jsonl"))
backend = tutor.generator.backend
os.environ.setdefault("LLM_FALLBACK_MODELS", "openai/gpt-oss-20b,qwen/qwen3.8-27b")
CKPT = ROOT / "data/research/ablation_rows.jsonl"
CKPT.parent.mkdir(parents=True, exist_ok=True)
done = {}
if CKPT.exists():
    for line in CKPT.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            done[(r["id"], r["variant"])] = r
questions = [json.loads(l) for l in (ROOT / "data/gold/eval_v2.jsonl").read_text(encoding="utf-8").splitlines() if l]


def call(fn, *a, **k):
    for attempt in range(6):  # free-tier rate limits: back off and retry
        try:
            return fn(*a, **k)
        except Exception as e:
            if attempt == 5:
                raise
            time.sleep(8 * (attempt + 1)) if "429" in str(e) else time.sleep(2)


def generate(q, evidence, grade):
    if not evidence:
        return "🤔 My textbook pages don't seem to cover that one."
    return call(lambda: backend.complete(backend._build_prompt(q, evidence, grade, "en"),
                                         temperature=0.3, max_tokens=450))


def closed_book(q, grade):
    return call(lambda: backend.complete(
        f"You are a friendly tutor for Indian school students. Answer for a Grade {grade} child in under 170 words:\n{q}",
        temperature=0.3, max_tokens=450))


def retrieve(variant, q, grade, subject):
    query = Query(id=f"a_{time.time_ns()}", text=q, grade=grade, subject=subject, query_type="conceptual")
    if variant in ("FULL", "EXT"):
        ev, _ = tutor._select_evidence(query)
        return ev
    allowed = tutor.retriever.filter_by_curriculum(query, allow_prerequisites=True)
    if not allowed:
        return []
    if variant == "B1":
        return [b for b, _ in tutor.retriever.search_sparse(q, allowed, top_k=3)]
    cands = tutor.retriever.search_hybrid(q, allowed_ids=allowed, top_k_each=20, rrf_k=60)
    if variant == "A2" and tutor.reranker:
        cands = [(b, s) for b, s in tutor.reranker.rerank(q, cands, top_k=12) if s >= -3.0]
    return [b for b, _ in cands[:3]]


RUBRIC = json.loads((ROOT / "data/gold/eval_v2_rubric.json").read_text(encoding="utf-8"))
QID = {q["text"]: q["id"] for q in questions}


def judge(q, ans, grade):
    """Reference-based scoring: correct if the answer states enough key facts from the answer key."""
    r = RUBRIC.get(QID.get(q, ""))
    if not r:
        return False
    hits = sum(any(re.search(p, ans, re.I) for p in fact) for fact in r["facts"])
    return hits >= r["need"]


VARIANTS = {"B0": "Closed-book LLM", "B1": "BM25 top-3", "A1": "Hybrid (BM25+dense, RRF)",
            "A2": "Hybrid + rerank", "FULL": "Full TRACE (+selector, neighbours)", "EXT": "Textbook-only (no LLM)"}
rows = {v: [] for v in VARIANTS}
t_all = time.time()
for qi, item in enumerate(questions, 1):
    q = item["text"]
    grade, subject, _ = tutor.detect_context(q)
    for v in VARIANTS:
        if (item["id"], v) in done:
            r = done[(item["id"], v)]
            if r.get("judge") != JUDGE:  # keep one consistent judge across all rows
                r["correct"] = judge(q, r["answer"], r["grade"]) if r["in_scope"] and not r["refused"] else False
                r["judge"] = JUDGE
                with CKPT.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(dict(r, variant=v), ensure_ascii=False) + "\n")
            rows[v].append(r)
            continue
        t0 = time.time()
        ev = [] if v == "B0" else retrieve(v, q, grade, subject)
        if v == "B0":
            ans = closed_book(q, grade)
        elif v == "EXT":
            ans = tutor.extract_answer(q, ev) if ev else "🤔 My textbook pages don't seem to cover that one."
        else:
            ans = generate(q, ev, grade)
        dt = time.time() - t0
        refused = bool(REFUSAL.search(ans))
        support = 0.0
        if ev and not refused:
            text = ans
            if v == "EXT":
                text = " ".join(l.lstrip("> ").strip() for l in ans.splitlines()[1:] if l.strip(" >"))
            support = tutor.faithfulness_gate.verify(text, [b.text for b in ev])["support_score"]
        ok = judge(q, ans, grade) if item["in_scope"] and not refused else False
        rows[v].append({"id": item["id"], "q": q, "in_scope": item["in_scope"], "grade": grade, "subject": subject,
                        "refused": refused, "correct": ok, "support": support, "latency": dt, "answer": ans[:1500],
                        "judge": JUDGE})
        with CKPT.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(dict(rows[v][-1], variant=v), ensure_ascii=False) + "\n")
    print(f"[{qi}/{len(questions)}] {q[:50]:50s} " + " ".join(
        f"{v}:{'R' if rows[v][-1]['refused'] else ('✓' if rows[v][-1]['correct'] else '·')}" for v in VARIANTS), flush=True)

summary = {}
for v, rs in rows.items():
    ins = [r for r in rs if r["in_scope"]]
    oos = [r for r in rs if not r["in_scope"]]
    answered = [r for r in ins if not r["refused"]]
    summary[v] = {
        "name": VARIANTS[v],
        "correct_pct": 100 * sum(r["correct"] for r in ins) / len(ins),
        "answered_pct": 100 * len(answered) / len(ins),
        "support_pct": 100 * (sum(r["support"] for r in answered) / len(answered) if answered and v != "B0" else 0.0),
        "declined_oos_pct": 100 * sum(r["refused"] for r in oos) / len(oos),
        "latency_s": sum(r["latency"] for r in rs) / len(rs),
    }
out = {"model": f"{backend.config.provider}:{backend.config.model}", "judge": JUDGE, "n_in_scope": sum(q["in_scope"] for q in questions),
       "n_out_of_scope": sum(not q["in_scope"] for q in questions), "summary": summary, "rows": rows,
       "runtime_s": round(time.time() - t_all, 1)}
(ROOT / "data/research").mkdir(parents=True, exist_ok=True)
(ROOT / "data/research/ablations.json").write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
md = ["# RAG ablations", "", f"Answer model: `{out['model']}` · judge: `{JUDGE}` · "
      f"{out['n_in_scope']} in-syllabus + {out['n_out_of_scope']} out-of-syllabus questions.", "",
      "| Variant | Correct % | Answered % | Textbook support % | Off-syllabus declined % | Latency s |",
      "|---|---|---|---|---|---|"]
for v, s in summary.items():
    md.append(f"| {v} · {s['name']} | {s['correct_pct']:.1f} | {s['answered_pct']:.1f} | {s['support_pct']:.1f} | "
              f"{s['declined_oos_pct']:.1f} | {s['latency_s']:.1f} |")
(ROOT / "reports/rag_ablations.md").write_text("\n".join(md), encoding="utf-8")
print("\n".join(md))
