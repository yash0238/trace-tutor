"""Synthetic students for evaluating the cognitive-testing loop.

Two generators, both learned from real ASSISTments data:
1. `BKTSimulator` - interpretable: each synthetic student/skill draws BKT parameters
   from the empirical distribution of real per-skill fits, then answers following
   the BKT generative process (learning between attempts, guess, slip).
2. `train_gan` - a sequence GAN (GRU generator + GRU critic, WGAN-GP, straight-through
   binarisation) trained directly on real 0/1 answer sequences. Baseline for comparison.

`compare` scores each generator against held-out real sequences.
`policy_experiment` uses the simulator to compare the adaptive loop with fixed and random quizzing.
"""
from __future__ import annotations

import random

import numpy as np

from .kt import BKTParams
from .mastery import LEVELS, MASTERED, ConceptGraph, StudentModel


# --------------------------------------------------------------------------- data helpers
def fixed_length(seqs, L: int = 30) -> np.ndarray:
    return np.array([s[:L] for s in seqs if len(s) >= L], dtype=np.float32)


class BKTSimulator:
    def __init__(self, fitted: list[BKTParams], seed: int = 0):
        self.fitted = fitted
        self.rng = np.random.default_rng(seed)

    def sample_params(self) -> BKTParams:
        return self.fitted[self.rng.integers(len(self.fitted))]

    def sequence(self, L: int, p: BKTParams | None = None) -> np.ndarray:
        p = p or self.sample_params()
        known = self.rng.random() < p.p_init
        out = np.zeros(L, dtype=np.float32)
        for t in range(L):
            out[t] = (self.rng.random() > p.p_slip) if known else (self.rng.random() < p.p_guess)
            known = known or self.rng.random() < p.p_learn
        return out

    def sequences(self, n: int, L: int = 30) -> np.ndarray:
        return np.stack([self.sequence(L) for _ in range(n)])


# --------------------------------------------------------------------------- GAN
def train_gan(real: np.ndarray, steps: int = 1500, seed: int = 0, log_every: int = 300):
    import torch
    import torch.nn as nn
    torch.manual_seed(seed)
    N, L = real.shape
    Z, H = 16, 64

    class Gen(nn.Module):
        def __init__(self):
            super().__init__()
            self.inp = nn.Linear(Z, H)
            self.rnn = nn.GRU(Z + 1, H, batch_first=True)
            self.out = nn.Linear(H, 1)

        def forward(self, z):  # z: (B, L, Z) noise per step; autoregressive on own answers
            B = z.shape[0]
            h = torch.tanh(self.inp(z[:, 0]))[None]
            prev = torch.zeros(B, 1, 1)
            outs = []
            for t in range(L):
                o, h = self.rnn(torch.cat([z[:, t:t + 1], prev], -1), h)
                p = torch.sigmoid(self.out(o))
                hard = (torch.rand_like(p) < p).float()
                x = hard + p - p.detach()          # straight-through binary sample
                outs.append(x)
                prev = x
            return torch.cat(outs, 1).squeeze(-1)

    class Critic(nn.Module):
        def __init__(self):
            super().__init__()
            self.rnn = nn.GRU(1, H, batch_first=True)
            self.out = nn.Linear(2 * H, 1)

        def forward(self, x):
            o, h = self.rnn(x[..., None])
            return self.out(torch.cat([h[-1], o.mean(1)], -1))

    G, D = Gen(), Critic()
    og = torch.optim.Adam(G.parameters(), 1e-3, betas=(0.5, 0.9))
    od = torch.optim.Adam(D.parameters(), 1e-3, betas=(0.5, 0.9))
    R = torch.tensor(real)
    B = 128
    log = []
    for step in range(steps):
        for _ in range(3):  # critic steps
            xr = R[torch.randint(N, (B,))]
            xf = G(torch.randn(B, L, Z)).detach()
            a = torch.rand(B, 1)
            xi = (a * xr + (1 - a) * xf).requires_grad_(True)
            gp = ((torch.autograd.grad(D(xi).sum(), xi, create_graph=True)[0].norm(dim=1) - 1) ** 2).mean()
            ld = D(xf).mean() - D(xr).mean() + 10 * gp
            od.zero_grad(); ld.backward(); od.step()
        lg = -D(G(torch.randn(B, L, Z))).mean()
        og.zero_grad(); lg.backward(); og.step()
        if step % log_every == 0:
            log.append({"step": step, "critic_loss": float(ld), "gen_loss": float(lg)})

    def sample(n: int) -> np.ndarray:
        with torch.no_grad():
            return G(torch.randn(n, L, Z)).numpy().round().astype(np.float32)
    return sample, log


# --------------------------------------------------------------------------- fidelity
def _stats(X: np.ndarray) -> dict:
    prev, cur = X[:, :-1].ravel(), X[:, 1:].ravel()
    return {
        "accuracy": float(X.mean()),
        "curve": X.mean(0),
        "p_c_after_c": float(cur[prev == 1].mean()) if (prev == 1).any() else 0.0,
        "p_c_after_w": float(cur[prev == 0].mean()) if (prev == 0).any() else 0.0,
        "first_half_vs_second": float(X[:, X.shape[1] // 2:].mean() - X[:, :X.shape[1] // 2].mean()),
    }


def compare(real_test: np.ndarray, synth: np.ndarray, seed: int = 0) -> dict:
    """Fidelity of synthetic sequences vs held-out real ones (lower = closer, disc 0.5 = ideal)."""
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import cross_val_score
    a, b = _stats(real_test), _stats(synth)
    n = min(len(real_test), len(synth))
    rng = np.random.default_rng(seed)
    X = np.vstack([real_test[rng.choice(len(real_test), n, False)], synth[rng.choice(len(synth), n, False)]])
    feats = np.hstack([X, X.cumsum(1) / np.arange(1, X.shape[1] + 1)])
    y = np.r_[np.ones(n), np.zeros(n)]
    disc = float(cross_val_score(LogisticRegression(max_iter=2000), feats, y, cv=5).mean())
    return {
        "accuracy_gap": abs(a["accuracy"] - b["accuracy"]),
        "learning_curve_mae": float(np.abs(a["curve"] - b["curve"]).mean()),
        "p_correct_after_correct_gap": abs(a["p_c_after_c"] - b["p_c_after_c"]),
        "p_correct_after_wrong_gap": abs(a["p_c_after_w"] - b["p_c_after_w"]),
        "improvement_gap": abs(a["first_half_vs_second"] - b["first_half_vs_second"]),
        "discriminator_accuracy": disc,
    }


def tstr_auc(train_synth: np.ndarray, real_test: np.ndarray) -> float:
    """Train-on-synthetic, test-on-real: fit one BKT on synthetic, predict real answers."""
    from sklearn.metrics import roc_auc_score
    from .kt import fit_skill, predict
    p, _ = fit_skill(list(train_synth), max_seqs=400)
    P = predict(np.array([list(p.to_dict().values())]), real_test)[0]
    return float(roc_auc_score(real_test.ravel(), P.ravel()))


# --------------------------------------------------------------------------- loop evaluation
class SimLearner:
    """A synthetic child with hidden true knowledge per (concept, level), BKT dynamics."""

    def __init__(self, sim: BKTSimulator, level_params: dict, rng: random.Random):
        self.sim, self.rng, self.lp = sim, rng, level_params
        self.known, self.par = {}, {}

    def _cell(self, c, lv):
        k = (c, lv)
        if k not in self.par:
            base = self.lp[lv]
            jitter = self.sim.sample_params()   # real-data spread around the level prior
            self.par[k] = BKTParams(
                p_init=float(np.clip((base["p_init"] + jitter.p_init) / 2, 0.01, 0.95)),
                p_learn=float(np.clip((base["p_learn"] + jitter.p_learn) / 2, 0.01, 0.6)),
                p_guess=base["p_guess"], p_slip=base["p_slip"])
            self.known[k] = self.rng.random() < self.par[k].p_init
        return self.par[k]

    def answer(self, c, lv) -> bool:
        p = self._cell(c, lv)
        ok = (self.rng.random() > p.p_slip) if self.known[(c, lv)] else (self.rng.random() < p.p_guess)
        if not self.known[(c, lv)] and self.rng.random() < p.p_learn:
            self.known[(c, lv)] = True
        return ok

    def true_mastery(self, cells) -> float:
        for c in cells:
            self._cell(*c)
        return float(np.mean([self.known[c] for c in cells]))


def policy_experiment(sim: BKTSimulator, level_params: dict, graph: ConceptGraph, grade: int = 5,
                      n_students: int = 300, budget: int = 40, seed: int = 0) -> dict:
    concepts = [c.id for c in graph.for_grade(grade)]
    cells = [(c, lv) for c in concepts for lv in LEVELS]
    results = {}
    for name in ("adaptive", "fixed_order", "random"):
        rng = random.Random(seed)
        gains, est_err, done = [], [], []
        for _ in range(n_students):
            kid = SimLearner(sim, level_params, rng)
            before = kid.true_mastery(cells)
            model = StudentModel(level_params)
            order = [(c, lv) for c in concepts for lv in LEVELS]
            for t in range(budget):
                if name == "adaptive":
                    step = model.next_step(graph, grade)
                    if step is None:
                        break
                    c, lv = step["concept"], step["level"]
                elif name == "fixed_order":
                    c, lv = order[t % len(order)]
                else:
                    c, lv = rng.choice(cells)
                model.update(c, lv, kid.answer(c, lv))
            touched = [k for k in cells if f"{k[0]}|{k[1]}" in model.state]
            gains.append(kid.true_mastery(cells) - before)
            if touched:
                est_err.append(np.mean([abs(model.p(*k) - kid.known[k]) for k in touched]))
            done.append(sum(model.p(*k) >= MASTERED and kid.known[k] for k in cells))
        results[name] = {"true_mastery_gain": float(np.mean(gains)),
                         "estimate_error": float(np.mean(est_err)),
                         "cells_correctly_certified_mastered": float(np.mean(done))}
    results["setup"] = {"students": n_students, "questions_each": budget, "grade": grade,
                        "concepts": len(concepts), "cells": len(cells)}
    return results
