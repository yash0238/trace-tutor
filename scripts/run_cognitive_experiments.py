"""Cognitive-level testing experiments (real data -> fitted BKT -> synthetic students).

Steps
1. Fit BKT per skill on real ASSISTments 2009 + 2015 (train split); evaluate on test split.
2. Derive Bloom-level parameters: skills ranked by mean correctness, quartiles -> remember..analyse.
   Saved to data/cognitive/level_params.json (the app's mastery model loads it).
3. Synthetic data: BKT simulator vs sequence GAN, both scored against held-out real sequences.
4. Simulation study of the adaptive loop vs fixed-order and random quizzing.
Writes reports/cognitive_experiments.md and data/cognitive/results.json.

Run:  python scripts/run_cognitive_experiments.py   (about 5-10 min on a laptop CPU)
"""
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from trace_tutor.cognitive.kt import evaluate, fit_all, load_3line, per_skill_sequences  # noqa: E402
from trace_tutor.cognitive.mastery import LEVELS, ConceptGraph  # noqa: E402
from trace_tutor.cognitive.simulate import (BKTSimulator, compare, fixed_length,  # noqa: E402
                                            policy_experiment, train_gan, tstr_auc)

EXT, OUT = ROOT / "data/external", ROOT / "data/cognitive"
OUT.mkdir(parents=True, exist_ok=True)
L = 30
res = {"datasets": {}}
t0 = time.time()

all_fits, real_train_seqs, real_test_seqs = [], [], []
for name in ("assist2009", "assist2015"):
    tr, te = load_3line(EXT / name / "train.csv"), load_3line(EXT / name / "test.csv")
    fits = fit_all(tr)
    ev = evaluate(fits, te)
    res["datasets"][name] = {"students_train": len(tr), "students_test": len(te),
                             "answers_train": int(sum(len(c) for _, c in tr)),
                             "skills_fitted": len(fits), "bkt_test": ev}
    print(name, res["datasets"][name], f"{time.time() - t0:.0f}s", flush=True)
    tr_by, te_by = per_skill_sequences(tr), per_skill_sequences(te)
    for s, p in fits.items():
        acc = float(np.mean(np.concatenate(tr_by[s])))
        all_fits.append((acc, p))
        real_train_seqs += tr_by[s]
        real_test_seqs += te_by.get(s, [])

# ---- Bloom-level parameters from real skill difficulty quartiles
all_fits.sort(key=lambda x: -x[0])          # easiest first
q = np.array_split(np.arange(len(all_fits)), 4)
levels = {}
for lv, idx in zip(LEVELS, q):
    ps = [all_fits[i][1] for i in idx]
    levels[lv] = {k: round(float(np.median([getattr(p, k) for p in ps])), 3)
                  for k in ("p_init", "p_learn", "p_guess", "p_slip")}
    levels[lv]["mean_correct"] = round(float(np.mean([all_fits[i][0] for i in idx])), 3)
    levels[lv]["skills"] = len(idx)
(OUT / "level_params.json").write_text(json.dumps(
    {"source": "BKT fits on ASSISTments 2009+2015, skill-difficulty quartiles", "levels": levels}, indent=2))
res["level_params"] = levels
print("levels", levels, flush=True)

# ---- synthetic data fidelity
fitted = [p for _, p in all_fits]
sim = BKTSimulator(fitted)
real_tr, real_te = fixed_length(real_train_seqs, L), fixed_length(real_test_seqs, L)
rng = np.random.default_rng(0)
if len(real_tr) > 6000:
    real_tr = real_tr[rng.choice(len(real_tr), 6000, replace=False)]
n = len(real_te)
synth_sim = sim.sequences(max(n, 2000), L)
print(f"training GAN on {len(real_tr)} real sequences ...", flush=True)
gan_sample, gan_log = train_gan(real_tr, steps=1500)
synth_gan = gan_sample(max(n, 2000))
res["fidelity"] = {
    "real_train_sequences": int(len(real_tr)), "real_test_sequences": int(n), "length": L,
    "real_vs_real(train)": compare(real_te, real_tr),
    "bkt_simulator": compare(real_te, synth_sim),
    "gan": compare(real_te, synth_gan),
    "tstr_auc": {"real_train": tstr_auc(real_tr, real_te), "bkt_simulator": tstr_auc(synth_sim, real_te),
                 "gan": tstr_auc(synth_gan, real_te)},
    "gan_training_log": gan_log,
}
print("fidelity", {k: v for k, v in res["fidelity"].items() if k != "gan_training_log"}, flush=True)

# ---- adaptive loop simulation
graph = ConceptGraph.load(ROOT / "data/graph/prerequisites.jsonl")
res["policy"] = {f"grade_{g}": policy_experiment(sim, levels, graph, grade=g) for g in (5, 8)}
res["runtime_sec"] = round(time.time() - t0, 1)
(OUT / "results.json").write_text(json.dumps(res, indent=2, default=float))

# ---- markdown report
def row(name, d):
    return (f"| {name} | {d['accuracy_gap']:.3f} | {d['learning_curve_mae']:.3f} | "
            f"{d['p_correct_after_correct_gap']:.3f} | {d['p_correct_after_wrong_gap']:.3f} | "
            f"{d['discriminator_accuracy']:.3f} |")

f = res["fidelity"]
md = ["# Cognitive-level testing: experiments", "",
      "All numbers produced by `scripts/run_cognitive_experiments.py` "
      f"(runtime {res['runtime_sec']}s). Real data: ASSISTments 2009 and 2015 (US school maths, "
      "public knowledge-tracing releases).", "",
      "## 1. Knowledge tracing on real data (held-out students)", "",
      "| Dataset | Train students | Answers | Skills fitted | AUC | RMSE | Accuracy |", "|---|---|---|---|---|---|---|"]
for k, d in res["datasets"].items():
    e = d["bkt_test"]
    md.append(f"| {k} | {d['students_train']} | {d['answers_train']} | {d['skills_fitted']} | "
              f"{e['auc']:.3f} | {e['rmse']:.3f} | {e['accuracy']:.3f} |")
md += ["", "## 2. Bloom-level parameters (from real skill difficulty quartiles)", "",
       "| Level | Mean correct | P(init) | P(learn) | P(guess) | P(slip) | Skills |", "|---|---|---|---|---|---|---|"]
for lv, d in levels.items():
    md.append(f"| {lv} | {d['mean_correct']} | {d['p_init']} | {d['p_learn']} | {d['p_guess']} | {d['p_slip']} | {d['skills']} |")
md += ["", "Assumption (to validate with children): higher Bloom level behaves like a harder skill.", "",
       f"## 3. Synthetic data fidelity (vs {f['real_test_sequences']} held-out real sequences of length {L})", "",
       "Lower gaps are better; discriminator accuracy 0.5 = indistinguishable from real.", "",
       "| Source | Accuracy gap | Learning-curve MAE | P(c after c) gap | P(c after w) gap | Discriminator acc |",
       "|---|---|---|---|---|---|",
       row("Real (train split) - reference", f["real_vs_real(train)"]), row("BKT simulator", f["bkt_simulator"]),
       row("Sequence GAN (WGAN-GP)", f["gan"]), "",
       "Train-on-synthetic, test-on-real BKT AUC: " + ", ".join(f"{k} {v:.3f}" for k, v in f["tstr_auc"].items()), "",
       "## 4. Adaptive loop vs fixed and random quizzing (300 simulated students, 40 questions each)", "",
       "| Grade | Policy | True mastery gain | Estimate error | Cells correctly certified mastered |", "|---|---|---|---|---|"]
for g, d in res["policy"].items():
    for pol in ("adaptive", "fixed_order", "random"):
        x = d[pol]
        md.append(f"| {g} | {pol} | {x['true_mastery_gain']:.3f} | {x['estimate_error']:.3f} | "
                  f"{x['cells_correctly_certified_mastered']:.2f} |")
md += ["", "Simulation evidence only: it shows the loop behaves as designed, not that children learn more.",
       "A pre/post study with real students is still required."]
(ROOT / "reports").mkdir(exist_ok=True)
(ROOT / "reports/cognitive_experiments.md").write_text("\n".join(md), encoding="utf-8")
print("done", res["runtime_sec"], "s")
