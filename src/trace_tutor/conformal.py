"""Grade-conditional (Mondrian) split-conformal routing: answer / clarify / refuse.

For a question we turn the cross-encoder scores of the retrieved pages into a probability
over textbook chapters (leaves = source_id):
    s_c = max CE score of chapter c's candidates,   p_c = softmax(s_c / T)
Nonconformity of the true chapter y:  a = 1 - p_y   (a = 1 if y was not retrieved at all).

Calibration (split conformal, Vovk et al. 2005; Angelopoulos & Bates 2021) is done
separately for every grade g (Mondrian / class-conditional conformal), so each grade gets
its own guarantee instead of the easy grades hiding the hard ones:
    qhat_g = ceil((n_g + 1)(1 - alpha)) / n_g  -quantile of {a_i : grade_i = g}
Prediction set C(x) = {c : 1 - p_c <= qhat_g}  ->  P(y in C) >= 1 - alpha  (per grade, marginally).

Chapters that were not retrieved keep a small probability (score = weakest retrieved - pad),
otherwise a miss at retrieval time could never be covered and the guarantee would break.

Routing
    refuse  : best CE score < floor (nothing in the textbook is relevant) or C is empty
    answer  : |C| == 1
    clarify : 2 <= |C| <= max_clarify  -> ask which chapter they mean (buttons in the app)
    broad   : |C| > max_clarify -> too many options to ask; answer from the top chapter, flagged uncertain
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np


def chapter_probs(candidates: Sequence[Tuple], temperature: float = 1.0,
                  universe: Optional[Sequence[str]] = None, pad: float = 2.0) -> Dict[str, float]:
    """Softmax over chapters. Chapters in `universe` that were not retrieved get a score
    `pad` below the weakest retrieved one, so they keep a small, non-zero probability and
    the conformal set can still reach them when the model is unsure."""
    best: Dict[str, float] = {}
    for b, s in candidates:
        s = float(s)
        if b.source_id not in best or s > best[b.source_id]:
            best[b.source_id] = s
    if not best:
        return {}
    if universe:
        low = min(best.values()) - pad
        for c in universe:
            best.setdefault(c, low)
    keys = list(best)
    z = np.array([best[k] for k in keys]) / max(temperature, 1e-6)
    z = np.exp(z - z.max())
    z /= z.sum()
    return dict(sorted(zip(keys, z.tolist()), key=lambda kv: -kv[1]))


def nonconformity(probs: Dict[str, float], gold: str) -> float:
    return 1.0 - probs.get(gold, 0.0)


def conformal_quantile(scores: Sequence[float], alpha: float) -> float:
    s = np.sort(np.asarray(scores, dtype=float))
    n = len(s)
    if n == 0:
        return 1.0
    k = math.ceil((n + 1) * (1 - alpha))
    return 1.0 if k > n else float(s[k - 1])


class MondrianRouter:
    def __init__(self, qhat: Dict[str, float], alpha: float = 0.1, temperature: float = 1.0,
                 floor: float = -3.0, max_clarify: int = 3, meta: Optional[dict] = None):
        self.qhat = {str(k): float(v) for k, v in qhat.items()}
        self.alpha, self.temperature, self.floor, self.max_clarify = alpha, temperature, floor, max_clarify
        self.meta = meta or {}

    @classmethod
    def fit(cls, rows: List[dict], alpha=0.1, temperature=1.0, floor=-3.0, max_clarify=3):
        """rows: [{grade, probs, gold}] from the calibration split."""
        by = {}
        for r in rows:
            by.setdefault(str(r["grade"]), []).append(nonconformity(r["probs"], r["gold"]))
        qhat = {g: conformal_quantile(v, alpha) for g, v in by.items()}
        qhat["*"] = conformal_quantile([x for v in by.values() for x in v], alpha)  # marginal fallback
        return cls(qhat, alpha, temperature, floor, max_clarify, {"n_cal": {g: len(v) for g, v in by.items()}})

    def q(self, grade) -> float:
        return self.qhat.get(str(grade), self.qhat.get("*", 1.0))

    def predict_set(self, probs: Dict[str, float], grade) -> List[str]:
        q = self.q(grade)
        return [c for c, p in probs.items() if 1.0 - p <= q + 1e-12]

    def route(self, candidates: Sequence[Tuple], grade, universe: Optional[Sequence[str]] = None) -> dict:
        if not candidates or max(float(s) for _, s in candidates) < self.floor:
            return {"action": "refuse", "set": [], "probs": {}}
        probs = chapter_probs(candidates, self.temperature, universe)
        cset = self.predict_set(probs, grade)
        if not cset:
            action = "refuse"
        elif len(cset) == 1:
            action = "answer"
        elif len(cset) <= self.max_clarify:
            action = "clarify"
        else:
            action = "broad"
        return {"action": action, "set": cset, "probs": probs}

    def save(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps({"qhat": self.qhat, "alpha": self.alpha, "temperature": self.temperature,
                                          "floor": self.floor, "max_clarify": self.max_clarify, "meta": self.meta},
                                         indent=1), encoding="utf-8")

    @classmethod
    def load(cls, path):
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(d["qhat"], d["alpha"], d["temperature"], d["floor"], d["max_clarify"], d.get("meta"))
