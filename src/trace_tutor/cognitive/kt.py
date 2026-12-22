"""Bayesian Knowledge Tracing (Corbett & Anderson, 1994) fitted on real student data.

Data format: the standard 3-line knowledge-tracing CSV used by the DKT/DKVMN
releases of ASSISTments (per student: n_answers / skill ids / 0-1 correctness).
Fitting is brute-force grid search per skill (Baker et al., 2010 style),
vectorised over the whole grid so it runs in seconds on a laptop CPU.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, asdict
from itertools import product
from pathlib import Path

import numpy as np


@dataclass
class BKTParams:
    p_init: float   # P(L0): knows the skill before practice
    p_learn: float  # P(T): learns it after one practice opportunity
    p_guess: float  # P(G): answers right without knowing
    p_slip: float   # P(S): answers wrong despite knowing

    def to_dict(self):
        return asdict(self)


def load_3line(path: str | Path) -> list[tuple[np.ndarray, np.ndarray]]:
    """Return [(skill_ids, correct)] per student, dropping empty fields."""
    lines = Path(path).read_text().splitlines()
    out = []
    for i in range(0, len(lines) - 2, 3):
        sk = [int(float(x)) for x in lines[i + 1].split(",") if x.strip()]
        co = [int(float(x)) for x in lines[i + 2].split(",") if x.strip()]
        n = min(len(sk), len(co))
        if n:
            out.append((np.array(sk[:n]), np.array(co[:n])))
    return out


def per_skill_sequences(students, max_len: int = 60) -> dict[int, list[np.ndarray]]:
    """Split each student's history into one answer sequence per skill."""
    by = defaultdict(list)
    for sk, co in students:
        for s in np.unique(sk):
            seq = co[sk == s][:max_len]
            if len(seq):
                by[int(s)].append(seq)
    return by


def _pad(seqs):
    T = max(len(s) for s in seqs)
    C = np.zeros((len(seqs), T))
    M = np.zeros((len(seqs), T), dtype=bool)
    for i, s in enumerate(seqs):
        C[i, :len(s)] = s
        M[i, :len(s)] = True
    return C, M


def predict(params: np.ndarray, C: np.ndarray) -> np.ndarray:
    """P(correct) before each answer. params: (G,4) grid -> (G,N,T)."""
    L0, T, G, S = (params[:, k][:, None] for k in range(4))
    L = np.repeat(L0, C.shape[0], axis=1)
    out = np.empty((params.shape[0],) + C.shape, dtype=np.float32)
    for t in range(C.shape[1]):
        pc = L * (1 - S) + (1 - L) * G
        out[:, :, t] = pc
        c = C[:, t][None, :]
        post = np.where(c == 1, L * (1 - S) / np.maximum(pc, 1e-9),
                        L * S / np.maximum(1 - pc, 1e-9))
        L = post + (1 - post) * T
    return out


GRID = np.array(list(product(
    [0.05, 0.15, 0.3, 0.45, 0.6, 0.75, 0.9],   # p_init
    [0.02, 0.06, 0.1, 0.15, 0.25, 0.35],       # p_learn
    [0.05, 0.12, 0.2, 0.28],                   # p_guess  (<0.3: identifiability)
    [0.03, 0.08, 0.13, 0.2],                   # p_slip   (<0.3)
)))


def fit_skill(seqs: list[np.ndarray], max_seqs: int = 300, seed: int = 0) -> tuple[BKTParams, float]:
    if len(seqs) > max_seqs:  # bound memory: grid x students x steps
        idx = np.random.default_rng(seed).choice(len(seqs), max_seqs, replace=False)
        seqs = [seqs[i] for i in idx]
    C, M = _pad(seqs)
    P = np.clip(predict(GRID, C), 1e-6, 1 - 1e-6)
    ll = (np.where(C == 1, np.log(P), np.log(1 - P)) * M).sum(axis=(1, 2))
    best = int(np.argmax(ll))
    return BKTParams(*map(float, GRID[best])), float(-ll[best] / M.sum())


def fit_all(students, min_answers: int = 150) -> dict[int, BKTParams]:
    fitted = {}
    for s, seqs in per_skill_sequences(students).items():
        if sum(len(x) for x in seqs) >= min_answers:
            fitted[s], _ = fit_skill(seqs)
    return fitted


def evaluate(fitted: dict[int, BKTParams], students) -> dict:
    """AUC / RMSE / accuracy of next-answer prediction on held-out students."""
    from sklearn.metrics import roc_auc_score
    ys, ps = [], []
    for s, seqs in per_skill_sequences(students).items():
        if s not in fitted:
            continue
        C, M = _pad(seqs)
        P = predict(np.array([list(fitted[s].to_dict().values())]), C)[0]
        ys.append(C[M]); ps.append(P[M])
    y, p = np.concatenate(ys), np.concatenate(ps)
    return {"auc": float(roc_auc_score(y, p)), "rmse": float(np.sqrt(((y - p) ** 2).mean())),
            "accuracy": float(((p >= 0.5) == y).mean()), "n_answers": int(len(y))}
