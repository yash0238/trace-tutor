"""Post-rerank stages: MMR diversification and a corpus knowledge-graph (KG) reranker.

Both are optional (configs/study.yaml -> retrieval.mmr / retrieval.kg) and operate on the
cross-encoder output [(Evidence, score), ...], so switching them off gives back the
original pipeline exactly.

MMR (Carbonell & Goldstein, SIGIR 1998)
    pick argmax  lam * rel(d) - (1 - lam) * max_{s in S} sim(d, s)
    rel = min-max normalised cross-encoder score, sim = MiniLM cosine.

Corpus KG
    Nodes: textbook concepts = unigrams/bigrams that recur in >= 3 bundles but in <= 3% of
    the corpus (so "the", "number" drop out and "photosynthesis", "place value" stay).
    Edges: concept-concept co-occurrence inside a bundle (weight = count, kept if >= 2),
    concept-chapter membership. Built from the corpus itself - no LLM, no hand labels.

KG reranker
    score = alpha * rel  +  beta * concept_overlap(query, bundle)  +  gamma * chapter_support
    concept_overlap = idf-weighted share of the query's concepts (incl. 1-hop KG
    neighbours at half weight) found in the bundle; chapter_support = share of the top
    candidates' relevance mass that sits in the bundle's chapter (topical coherence).
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

_WORD = re.compile(r"[a-z][a-z\-]+")
_STOP = None


def _stop():
    global _STOP
    if _STOP is None:
        from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS
        _STOP = set(ENGLISH_STOP_WORDS) | {
            "let", "lets", "us", "also", "like", "using", "used", "use", "find", "look", "shown",
            "given", "page", "chapter", "activity", "figure", "fig", "write", "make", "take",
            "try", "think", "discuss", "answer", "question", "questions", "class", "children",
        }
    return _STOP


def _norm(w: str) -> str:
    w = w.strip("-")
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 4 and w.endswith("es") and w[-3] in "sxz":
        return w[:-2]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def terms(text: str) -> List[str]:
    stop = _stop()
    toks = [_norm(t) for t in _WORD.findall(text.lower())]
    toks = [t for t in toks if len(t) >= 3]
    out = [t for t in toks if t not in stop and len(t) >= 4]
    for a, b in zip(toks, toks[1:]):
        if a not in stop and b not in stop:
            out.append(f"{a} {b}")
    return out


def _minmax(xs: Sequence[float]) -> List[float]:
    if not xs:
        return []
    lo, hi = min(xs), max(xs)
    return [1.0 if hi - lo < 1e-9 else (x - lo) / (hi - lo) for x in xs]


# ----------------------------------------------------------------------------- MMR
def mmr(candidates: List[Tuple], vec_of, lam: float = 0.7, k: Optional[int] = None) -> List[Tuple]:
    """Re-order candidates by maximal marginal relevance. vec_of(bundle) -> unit vector."""
    if len(candidates) < 3:
        return list(candidates)
    k = k or len(candidates)
    rel = _minmax([float(s) for _, s in candidates])
    V = np.stack([vec_of(b) for b, _ in candidates])
    sim = V @ V.T
    chosen, rest = [], list(range(len(candidates)))
    while rest and len(chosen) < k:
        if not chosen:
            j = max(rest, key=lambda i: rel[i])
        else:
            j = max(rest, key=lambda i: lam * rel[i] - (1 - lam) * float(sim[i, chosen].max()))
        chosen.append(j)
        rest.remove(j)
    return [candidates[i] for i in chosen] + [candidates[i] for i in rest]


# ----------------------------------------------------------------------------- KG
class CorpusKG:
    def __init__(self, idf: Dict[str, float], bundle_concepts: Dict[str, List[str]],
                 neighbours: Dict[str, List[str]], chapters: Dict[str, List[str]], n_edges: int = 0):
        self.idf = idf
        self.bundle_concepts = {k: set(v) for k, v in bundle_concepts.items()}
        self.neighbours = neighbours
        self.chapters = chapters
        self.n_edges = n_edges

    # ---- build / io
    @classmethod
    def build(cls, bundles, min_df: int = 3, max_df_frac: float = 0.03, min_edge: int = 2, max_nbrs: int = 8):
        per = {b.id: set(terms(b.text)) for b in bundles}
        df = Counter(t for ts in per.values() for t in ts)
        n = len(bundles)
        vocab = {t for t, c in df.items() if min_df <= c <= max_df_frac * n}
        idf = {t: math.log(n / df[t]) for t in vocab}
        bc = {bid: sorted(ts & vocab) for bid, ts in per.items()}
        co = Counter()
        for ts in bc.values():
            ts = ts[:40]
            for i, a in enumerate(ts):
                for c in ts[i + 1:]:
                    co[(a, c)] += 1
        nb = defaultdict(list)
        edges = 0
        for (a, c), w in co.most_common():
            if w < min_edge:
                break
            edges += 1
            if len(nb[a]) < max_nbrs:
                nb[a].append(c)
            if len(nb[c]) < max_nbrs:
                nb[c].append(a)
        chapters = defaultdict(set)
        for b in bundles:
            chapters[b.source_id].update(bc[b.id])
        return cls(idf, bc, dict(nb), {k: sorted(v) for k, v in chapters.items()}, edges)

    def save(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps({
            "idf": self.idf, "bundle_concepts": {k: sorted(v) for k, v in self.bundle_concepts.items()},
            "neighbours": self.neighbours, "chapters": self.chapters, "n_edges": self.n_edges,
        }), encoding="utf-8")

    @classmethod
    def load(cls, path):
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(d["idf"], d["bundle_concepts"], d["neighbours"], d["chapters"], d.get("n_edges", 0))

    def stats(self) -> dict:
        return {"concepts": len(self.idf), "co_occurrence_edges": self.n_edges,
                "chapter_membership_edges": sum(len(v) for v in self.chapters.values()),
                "chapters": len(self.chapters)}

    # ---- scoring
    def query_concepts(self, text: str) -> Dict[str, float]:
        q = {t: self.idf[t] for t in terms(text) if t in self.idf}
        for t in list(q):
            for n in self.neighbours.get(t, [])[:4]:
                if n not in q:
                    q[n] = 0.5 * self.idf[n]
        return q

    def concept_overlap(self, qc: Dict[str, float], bundle_id: str) -> float:
        if not qc:
            return 0.0
        have = self.bundle_concepts.get(bundle_id, ())
        return sum(w for t, w in qc.items() if t in have) / sum(qc.values())

    def rerank(self, query: str, candidates: List[Tuple], alpha=0.4, beta=0.35, gamma=0.25) -> List[Tuple]:
        if len(candidates) < 2:
            return list(candidates)
        rel = _minmax([float(s) for _, s in candidates])
        qc = self.query_concepts(query)
        mass = defaultdict(float)
        for (b, _), r in zip(candidates, rel):
            mass[b.source_id] += r
        tot = sum(mass.values()) or 1.0
        scored = []
        for (b, s), r in zip(candidates, rel):
            k = alpha * r + beta * self.concept_overlap(qc, b.id) + gamma * mass[b.source_id] / tot
            scored.append((k, b, s))
        scored.sort(key=lambda x: -x[0])
        return [(b, s) for _, b, s in scored]
