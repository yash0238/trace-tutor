"""End-to-end checks for the v2 research features (conformal routing, MMR, corpus KG, CLIP figures).

Run: python tests/test_v2_features.py      (plain script; exits non-zero on the first failure)
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.modules["_asyncio"] = None  # Windows/Py3.13 torch+asyncio crash workaround
sys.path.insert(0, str(ROOT / "src"))
import numpy as np  # noqa: E402

PASSED = []
sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def check(name, cond, info=""):
    if not cond:
        print(f"FAIL  {name} {info}")
        sys.exit(1)
    PASSED.append(name)
    print(f"ok    {name} {info}")


class B:  # minimal Evidence stand-in
    def __init__(self, id, source_id, text="", page=1):
        self.id, self.source_id, self.text, self.page = id, source_id, text, page


def unit_tests():
    from trace_tutor.conformal import MondrianRouter, chapter_probs, conformal_quantile
    from trace_tutor.rerank_plus import CorpusKG, mmr, terms

    # conformal quantile + empirical coverage on synthetic exchangeable data
    rng = np.random.default_rng(0)
    q = conformal_quantile(rng.random(999), 0.1)
    check("conformal quantile", abs(q - 0.9) < 0.02, f"q={q:.3f}")
    cov = []
    for _ in range(200):
        cal, test = rng.random(200), rng.random(200)
        cov.append(np.mean(test <= conformal_quantile(cal, 0.1)))
    check("split-conformal coverage >= 90% on average", np.mean(cov) >= 0.895, f"{np.mean(cov):.3f}")

    cands = [(B("a", "ch1"), 5.0), (B("b", "ch1"), 2.0), (B("c", "ch2"), 4.5), (B("d", "ch3"), -6.0)]
    pr = chapter_probs(cands, 1.0, universe=["ch1", "ch2", "ch3", "ch4"])
    check("chapter probs sum to 1, unseen chapter > 0", abs(sum(pr.values()) - 1) < 1e-6 and pr["ch4"] > 0)
    r = MondrianRouter({"5": 0.7, "*": 0.7}, floor=-3.0)
    check("route clarify between two close chapters", r.route(cands, 5)["action"] == "clarify")
    check("route refuse below floor", r.route([(B("x", "ch1"), -8.0)], 5)["action"] == "refuse")
    check("route answer when one chapter dominates", r.route([(B("a", "ch1"), 9.0), (B("c", "ch2"), 1.0)], 5)["action"] == "answer")

    # MMR: two near-identical items + one different -> different item moves up
    vecs = {"a": np.array([1, 0.0]), "b": np.array([0.999, 0.045]), "c": np.array([0.6, 0.8]), "d": np.array([0.0, 1.0])}
    vecs = {k: v / np.linalg.norm(v) for k, v in vecs.items()}
    out = mmr([(B("a", "x"), 3.0), (B("b", "x"), 2.9), (B("c", "y"), 2.5), (B("d", "z"), 0.0)], lambda b: vecs[b.id], 0.5)
    check("MMR promotes the non-redundant page", [b.id for b, _ in out][:3] == ["a", "c", "b"], str([b.id for b, _ in out]))

    # KG on a toy corpus
    docs = [B(f"d{i}", f"ch{i % 2}", t) for i, t in enumerate(
        ["plants make food by photosynthesis in green leaves"] * 3 + ["magnets attract iron and steel objects"] * 3
        + ["sunlight water and carbon dioxide help photosynthesis"] * 2 + ["a compass needle is a small magnet"] * 2)]
    kg = CorpusKG.build(docs, min_df=2, max_df_frac=0.9)
    check("KG extracts concepts", "photosynthesi" in kg.idf or "photosynthesis" in kg.idf, f"{kg.stats()}")
    check("terms keeps bigrams", any(" " in t for t in terms("green leaves make food")))
    rr = kg.rerank("how does photosynthesis happen", [(docs[3], 1.0), (docs[0], 0.95), (docs[6], 0.0)])
    check("KG rerank prefers concept match", rr[0][0].id == "d0")


def tutor_tests():
    from trace_tutor.schema import Query
    from trace_tutor.tutor import TRACETutor
    t0 = time.time()
    tutor = TRACETutor(config_path=str(ROOT / "configs/study.yaml"), bundles_path=str(ROOT / "data/bundles/corpus_all.jsonl"))
    check("tutor loads", tutor.retriever is not None, f"{time.time() - t0:.0f}s")
    q = Query(id="t", text="What is photosynthesis?", grade=7, subject="Science")

    tutor.flags = {"kg": False, "mmr": False}
    base, _ = tutor._select_evidence(q)
    tutor.flags = None
    default, _ = tutor._select_evidence(q)
    check("flags off == config default (original pipeline)", [b.id for b in base] == [b.id for b in default])
    tutor.flags = {"kg": True, "mmr": True}
    both, reason = tutor._select_evidence(q)
    check("KG + MMR pipeline returns evidence", bool(both), reason or "")
    tutor.flags = None

    check("chapter titles loaded", len(tutor.chapter_titles) == 80)
    check("KG loaded", tutor.kg is not None and tutor.kg.stats()["concepts"] > 1000, str(tutor.kg.stats()))
    check("router loaded", tutor.router is not None)
    r = tutor.route_question("What is photosynthesis?", 7, "Science")
    check("route_question in-scope not refused", r and r["action"] != "refuse", r and r["action"])
    r2 = tutor.route_question("Who won the football world cup in 2022?", 7, "Science")
    check("route_question off-syllabus refused", r2 and r2["action"] == "refuse", r2 and r2["action"])

    sid = default[0].source_id
    other = next(c for c in tutor.chapter_titles if c != sid and c.startswith("ncert_science_g7"))
    qc = Query(id="t2", text="What is photosynthesis?", grade=7, subject="Science", chapter_id=other)
    ev, _ = tutor._select_evidence(qc)
    check("chapter restriction respected", all(b.source_id == other for b in ev) or not ev, other)

    res = tutor.ask_stream("What is photosynthesis?", 7, "Science", extractive=True, chapter=sid)
    txt = "".join(res["stream"])
    check("ask_stream with chapter (extractive) works", bool(res["evidence"]) and len(txt) > 20)

    from trace_tutor.figures import figure_index
    fi = figure_index()
    if fi is None:
        print("skip  figures (data/figures not built)")
        return
    figs = fi.figures_for_evidence("What is photosynthesis?", default, k=2)
    check("figures_for_evidence runs", isinstance(figs, list), f"{len(figs)} figures")
    from PIL import Image
    row = fi.rows[0]
    with Image.open(ROOT / row["path"]) as im:
        hit = fi.search_by_image(im, k=1)
    check("photo search finds the same textbook figure", hit and hit[0]["fig_id"] == row["fig_id"],
          f"score={hit[0]['score']:.3f}" if hit else "")


if __name__ == "__main__":
    unit_tests()
    tutor_tests()
    print(f"\nALL {len(PASSED)} CHECKS PASSED")
