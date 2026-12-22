"""Retrieval ablations + MMR + corpus-KG reranker + grade-conditional conformal routing.

Silver set (leakage-controlled, built from the textbook itself, no LLM):
  * queries = question-style textbook sentences (end with "?", 6-40 words) plus definition
    sentences ("... is called ...", "... are known as ...") - what children actually ask;
  * gold    = the chapter leaf (source_id) the sentence came from;
  * leakage = the query's whole PAGE is removed from the index for that query, so the system
    must find the chapter from *other* pages (no string matching against itself).
  Retrieval runs exactly as in the app: subject + grade <= student's grade.

Metrics (chapter level): Hit@1, Hit@3, MRR, with 95% bootstrap CIs (1,000 resamples).
Conformal: per-grade 50/50 calibration/test split; coverage, mean set size, routing mix,
vs a marginal (one-quantile) baseline. Out-of-syllabus questions from eval_v2 test refusals.

Writes data/kg/corpus_kg.json, data/conformal/router.json, data/gold/silver_retrieval.jsonl,
data/research/retrieval_eval.json, reports/retrieval_eval.md
Run: python scripts/run_retrieval_eval.py  [--limit N]
"""
import argparse
import json
import random
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.modules["_asyncio"] = None  # Windows/Py3.13 torch+asyncio crash workaround
sys.path.insert(0, str(ROOT / "src"))
import numpy as np  # noqa: E402

from trace_tutor.conformal import MondrianRouter, chapter_probs, conformal_quantile, nonconformity  # noqa: E402
from trace_tutor.rerank_plus import CorpusKG, mmr  # noqa: E402
from trace_tutor.schema import Query  # noqa: E402
from trace_tutor.tutor import TRACETutor  # noqa: E402

DEFN = re.compile(r"\b(is|are) (called|known as|defined as)\b", re.I)
PAGE = re.compile(r"^(.*_p\d+)_a\d+$")
ALPHA = 0.10


def build_silver(bundles, per_grade_cap=120, seed=0):
    rng = random.Random(seed)
    by = defaultdict(list)
    for b in bundles:
        t = " ".join(b.text.split())
        for s in re.split(r"(?<=[.?!])\s+", t):
            n = len(s.split())
            if 6 <= n <= 40 and (s.endswith("?") or DEFN.search(s)) and sum(c.isalpha() for c in s) > 0.6 * len(s):
                by[b.grade].append({"query": s, "gold": b.source_id, "grade": b.grade, "subject": b.subject,
                                    "page": PAGE.match(b.id).group(1) if PAGE.match(b.id) else b.id, "bundle": b.id})
    out = []
    for g in sorted(by):
        seen, rows = set(), []
        for r in by[g]:
            if r["query"].lower() not in seen:
                seen.add(r["query"].lower())
                rows.append(r)
        rng.shuffle(rows)
        out += rows[:per_grade_cap]
    return out


def first_hit(ranked, gold):
    for i, b in enumerate(ranked):
        if b.source_id == gold:
            return i + 1
    return None


def boot(xs, n=1000, seed=0):
    xs = np.asarray(xs, dtype=float)
    rng = np.random.default_rng(seed)
    m = [xs[rng.integers(0, len(xs), len(xs))].mean() for _ in range(n)]
    return round(100 * xs.mean(), 1), round(100 * np.percentile(m, 2.5), 1), round(100 * np.percentile(m, 97.5), 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--reuse", action="store_true", help="reuse cached per-query retrieval rows")
    args = ap.parse_args()
    t0 = time.time()
    tutor = TRACETutor(config_path=str(ROOT / "configs/study.yaml"), bundles_path=str(ROOT / "data/bundles/corpus_all.jsonl"))
    R, CE = tutor.retriever, tutor.reranker
    kg = CorpusKG.build(R.bundles)
    kg.save(ROOT / "data/kg/corpus_kg.json")
    print("KG", kg.stats(), flush=True)
    silver = build_silver(R.bundles)
    if args.limit:
        silver = silver[: args.limit]
    (ROOT / "data/gold").mkdir(parents=True, exist_ok=True)
    with open(ROOT / "data/gold/silver_retrieval.jsonl", "w", encoding="utf-8") as fh:
        for r in silver:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print("silver", len(silver), {g: sum(1 for r in silver if r["grade"] == g) for g in range(3, 9)}, flush=True)

    page_ids = defaultdict(set)
    for b in R.bundles:
        m = PAGE.match(b.id)
        page_ids[m.group(1) if m else b.id].add(b.id)
    vec = lambda b: R.embeddings[R.id_to_idx[b.id]]  # noqa: E731
    variants = ["BM25 (no filter)", "BM25", "Dense", "Hybrid (RRF)", "+ Cross-encoder", "+ CE + MMR",
                "+ CE + KG", "+ CE + KG + MMR"]
    ranks = {v: [] for v in variants}
    redund = {v: [] for v in variants}
    conf_rows = []
    all_ids = set(R.bundle_ids)
    cache = ROOT / "data/research/retrieval_rows.json"
    if args.reuse and cache.exists():
        c = json.loads(cache.read_text(encoding="utf-8"))
        ranks, redund, conf_rows = c["ranks"], c["redund"], c["conf_rows"]
        silver = silver[: len(conf_rows)]
    for i, r in enumerate(silver if not conf_rows else []):
        q = Query(id=f"s{i}", text=r["query"], grade=r["grade"], subject=r["subject"])
        allowed = R.filter_by_curriculum(q, allow_prerequisites=True) - page_ids[r["page"]]
        unf = all_ids - page_ids[r["page"]]
        ranked = {
            "BM25 (no filter)": [b for b, _ in R.search_sparse(q.text, unf, 20)],
            "BM25": [b for b, _ in R.search_sparse(q.text, allowed, 20)],
            "Dense": [b for b, _ in R.search_dense(q.text, allowed, 20)],
        }
        hyb = R.search_hybrid(q.text, allowed, top_k_each=20, rrf_k=60)
        ranked["Hybrid (RRF)"] = [b for b, _ in hyb]
        ce = CE.rerank(q.text, hyb, top_k=12)
        tail = [b for b, _ in hyb[12:]]
        ranked["+ Cross-encoder"] = [b for b, _ in ce] + tail
        ranked["+ CE + MMR"] = [b for b, _ in mmr(ce, vec, 0.7)] + tail
        kgr = kg.rerank(q.text, ce)
        ranked["+ CE + KG"] = [b for b, _ in kgr] + tail
        ranked["+ CE + KG + MMR"] = [b for b, _ in mmr(kgr, vec, 0.7)] + tail
        for v in variants:
            ranks[v].append(first_hit(ranked[v], r["gold"]))
            top = np.stack([vec(b) for b in ranked[v][:3]]) if len(ranked[v]) >= 3 else None
            redund[v].append(float((top @ top.T)[np.triu_indices(3, 1)].mean()) if top is not None else 0.0)
        universe = sorted({R.bundles[R.id_to_idx[x]].source_id for x in allowed})
        conf_rows.append({"grade": r["grade"], "gold": r["gold"], "universe": universe,
                          "ce": [(b.source_id, float(s)) for b, s in ce]})
        if i % 50 == 0:
            print(f"{i}/{len(silver)} {time.time() - t0:.0f}s", flush=True)

    if not (args.reuse and cache.exists()):
        cache.write_text(json.dumps({"ranks": ranks, "redund": redund, "conf_rows": conf_rows}), encoding="utf-8")
    retrieval = {}
    for v in variants:
        rk = ranks[v]
        retrieval[v] = {"hit1": boot([x == 1 for x in rk]), "hit3": boot([x is not None and x <= 3 for x in rk]),
                        "mrr": boot([1 / x if x else 0 for x in rk]),
                        "redundancy3": round(float(np.mean(redund[v])), 3)}
    per_grade = {}
    for v in ["Hybrid (RRF)", "+ Cross-encoder", "+ CE + KG"]:
        per_grade[v] = {g: round(100 * np.mean([ranks[v][i] == 1 for i, r in enumerate(silver) if r["grade"] == g]), 1)
                        for g in range(3, 9)}

    # ---------------- conformal: per grade, tune(20%) / calibrate(40%) / test(40%)
    class _B:  # light stand-in for Evidence (only source_id is needed)
        __slots__ = ("source_id",)

        def __init__(self, s):
            self.source_id = s
    for row in conf_rows:
        row["cands"] = [(_B(s), sc) for s, sc in row["ce"]]
    floor = tutor.config["retrieval"]["reranker"].get("min_score", -3.0)

    def probs_rows(T, idx):
        return [{"grade": conf_rows[i]["grade"], "gold": conf_rows[i]["gold"],
                 "probs": chapter_probs(conf_rows[i]["cands"], T, conf_rows[i]["universe"])} for i in idx]

    def run_conformal(alpha, seed):
        rng = random.Random(seed)
        by_g = defaultdict(list)
        for i, row in enumerate(conf_rows):
            by_g[row["grade"]].append(i)
        tune, cal, test = [], [], []
        for g, ix in sorted(by_g.items()):
            ix = ix[:]
            rng.shuffle(ix)
            n = len(ix)
            tune += ix[: n // 5]
            cal += ix[n // 5: n // 5 + 2 * n // 5]
            test += ix[n // 5 + 2 * n // 5:]
        best = None
        for T in (0.5, 1.0, 1.5, 2.0, 3.0):
            rows = probs_rows(T, tune)
            rt = MondrianRouter.fit(rows, alpha, T)
            size = np.mean([len(rt.predict_set(r["probs"], r["grade"])) for r in rows])
            if best is None or size < best[0]:
                best = (size, T)
        T = best[1]
        crow = probs_rows(T, cal)
        router = MondrianRouter.fit(crow, alpha, T, floor=floor)
        marg_q = conformal_quantile([nonconformity(r["probs"], r["gold"]) for r in crow], alpha)
        out = {"alpha": alpha, "temperature": T, "qhat": router.qhat, "n_cal": len(cal), "n_test": len(test), "per_grade": {}}
        trows = probs_rows(T, test)
        for g in range(3, 9):
            rs = [(r, conf_rows[i]) for r, i in zip(trows, test) if r["grade"] == g]
            if not rs:
                continue
            sets = [router.predict_set(r["probs"], g) for r, _ in rs]
            msets = [[c for c, p in r["probs"].items() if 1 - p <= marg_q + 1e-12] for r, _ in rs]
            acts = [router.route(c["cands"], g, c["universe"])["action"] for _, c in rs]
            out["per_grade"][g] = {
                "n": len(rs), "coverage": round(100 * np.mean([r["gold"] in st for (r, _), st in zip(rs, sets)]), 1),
                "marginal_coverage": round(100 * np.mean([r["gold"] in st for (r, _), st in zip(rs, msets)]), 1),
                "set_size": round(float(np.mean([len(st) for st in sets])), 2),
                **{a: round(100 * acts.count(a) / len(acts), 1) for a in ("answer", "clarify", "broad", "refuse")},
                "top1_acc": round(100 * np.mean([next(iter(r["probs"]), None) == r["gold"] for r, _ in rs]), 1)}
        allr = list(out["per_grade"].values())
        out["overall"] = {k: round(sum(x[k] * x["n"] for x in allr) / sum(x["n"] for x in allr), 2)
                          for k in ("coverage", "marginal_coverage", "set_size", "answer", "clarify", "broad", "refuse", "top1_acc")}
        out["min_grade_coverage"] = {"mondrian": min(x["coverage"] for x in allr),
                                     "marginal": min(x["marginal_coverage"] for x in allr)}
        return out, router

    conformal, router = run_conformal(ALPHA, 1)
    # stability: average over 20 random splits (single splits of ~48/grade are noisy)
    reps = [run_conformal(ALPHA, s)[0] for s in range(20)]
    conformal["repeated_splits"] = {
        "n_splits": 20,
        "coverage_mean": round(float(np.mean([r["overall"]["coverage"] for r in reps])), 1),
        "marginal_coverage_mean": round(float(np.mean([r["overall"]["marginal_coverage"] for r in reps])), 1),
        "worst_grade_mondrian_mean": round(float(np.mean([r["min_grade_coverage"]["mondrian"] for r in reps])), 1),
        "worst_grade_marginal_mean": round(float(np.mean([r["min_grade_coverage"]["marginal"] for r in reps])), 1),
        "per_grade_coverage_mean": {g: round(float(np.mean([r["per_grade"][g]["coverage"] for r in reps])), 1) for g in reps[0]["per_grade"]},
        "set_size_mean": round(float(np.mean([r["overall"]["set_size"] for r in reps])), 2)}
    alt, _ = run_conformal(0.2, 1)
    conformal["alpha_0.2"] = {"overall": alt["overall"], "qhat": alt["qhat"]}
    router.save(ROOT / "data/conformal/router.json")

    # out-of-syllabus routing on the hand-written eval set
    gold = [json.loads(l) for l in (ROOT / "data/gold/eval_v2.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    oos = {"in_scope_answer_or_clarify": [], "out_of_scope_refused": []}
    for q in gold:
        g, subj, _ = tutor.detect_context(q["text"])
        qq = Query(id=q["id"], text=q["text"], grade=g, subject=subj)
        allowed = R.filter_by_curriculum(qq, True)
        ce = CE.rerank(qq.text, R.search_hybrid(qq.text, allowed, 20, 60), top_k=12)
        uni = sorted({R.bundles[R.id_to_idx[x]].source_id for x in allowed})
        a = router.route(ce, qq.grade, uni)["action"]
        oos_q = not q.get("in_scope", True)
        key = "out_of_scope_refused" if oos_q else "in_scope_answer_or_clarify"
        oos[key].append(a == "refuse" if oos_q else a != "refuse")
    conformal["eval_v2"] = {k: round(100 * np.mean(v), 1) if v else None for k, v in oos.items()}
    conformal["eval_v2_n"] = {k: len(v) for k, v in oos.items()}

    res = {"n_queries": len(silver), "kg": kg.stats(), "retrieval": retrieval, "hit1_per_grade": per_grade,
           "conformal": conformal, "seconds": round(time.time() - t0)}
    (ROOT / "data/research").mkdir(parents=True, exist_ok=True)
    (ROOT / "data/research/retrieval_eval.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
    write_report(res)
    print(json.dumps({v: retrieval[v]["hit1"] for v in variants}), "\n", json.dumps(conformal["overall"]))


def write_report(res):
    L = ["# Retrieval, MMR, KG reranker and conformal routing", "",
         f"Silver queries: {res['n_queries']} (textbook questions/definitions, own page held out). "
         f"Gold = chapter. 95% bootstrap CIs.", "",
         "| Variant | Hit@1 | Hit@3 | MRR | Redundancy@3 (lower = more varied pages) |", "|---|---|---|---|---|"]
    f = lambda t: f"{t[0]} [{t[1]}, {t[2]}]"  # noqa: E731
    for v, m in res["retrieval"].items():
        L.append(f"| {v} | {f(m['hit1'])} | {f(m['hit3'])} | {f(m['mrr'])} | {m['redundancy3']} |")
    k = res["kg"]
    L += ["", f"Corpus KG: {k['concepts']} concepts, {k['co_occurrence_edges']} co-occurrence edges, "
          f"{k['chapter_membership_edges']} concept-chapter edges over {k['chapters']} chapters.", ""]
    c = res["conformal"]
    L += [f"## Conformal routing (alpha={c['alpha']}, target coverage {100 * (1 - c['alpha']):.0f}%, T={c['temperature']})", "",
          "| Grade | n | Coverage (Mondrian) | Coverage (marginal) | Set size | Answer | Clarify | Broad | Refuse |",
          "|---|---|---|---|---|---|---|---|---|"]
    for g, x in c["per_grade"].items():
        L.append(f"| {g} | {x['n']} | {x['coverage']} | {x['marginal_coverage']} | {x['set_size']} | {x['answer']} | {x['clarify']} | {x['broad']} | {x['refuse']} |")
    o = c["overall"]
    rs = c["repeated_splits"]
    L += [f"| all | {c['n_test']} | {o['coverage']} | {o['marginal_coverage']} | {o['set_size']} | {o['answer']} | {o['clarify']} | {o['broad']} | {o['refuse']} |",
          "", f"Over {rs['n_splits']} random splits: coverage {rs['coverage_mean']}% (Mondrian) vs {rs['marginal_coverage_mean']}% (marginal); "
          f"worst grade {rs['worst_grade_mondrian_mean']}% vs {rs['worst_grade_marginal_mean']}%; mean set size {rs['set_size_mean']}. "
          f"Per grade: {rs['per_grade_coverage_mean']}.",
          f"alpha=0.2 (target 80%): coverage {c['alpha_0.2']['overall']['coverage']}%, set size {c['alpha_0.2']['overall']['set_size']}.",
          "", f"Worst-grade coverage: Mondrian {c['min_grade_coverage']['mondrian']}% vs marginal {c['min_grade_coverage']['marginal']}%.",
          f"Hand-written eval_v2: in-scope not refused {c['eval_v2']['in_scope_answer_or_clarify']}% (n={c['eval_v2_n']['in_scope_answer_or_clarify']}), "
          f"out-of-syllabus refused {c['eval_v2']['out_of_scope_refused']}% (n={c['eval_v2_n']['out_of_scope_refused']}).", ""]
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports/retrieval_eval.md").write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    main()
