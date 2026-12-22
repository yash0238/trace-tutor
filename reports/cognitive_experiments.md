# Cognitive-level testing: experiments

All numbers produced by `scripts/run_cognitive_experiments.py` (runtime 1531.0s). Real data: ASSISTments 2009 and 2015 (US school maths, public knowledge-tracing releases).

## 1. Knowledge tracing on real data (held-out students)

| Dataset | Train students | Answers | Skills fitted | AUC | RMSE | Accuracy |
|---|---|---|---|---|---|---|
| assist2009 | 3361 | 407967 | 102 | 0.745 | 0.431 | 0.726 |
| assist2015 | 13935 | 484040 | 100 | 0.698 | 0.420 | 0.744 |

## 2. Bloom-level parameters (from real skill difficulty quartiles)

| Level | Mean correct | P(init) | P(learn) | P(guess) | P(slip) | Skills |
|---|---|---|---|---|---|---|
| remember | 0.864 | 0.9 | 0.35 | 0.28 | 0.08 | 51 |
| understand | 0.753 | 0.75 | 0.25 | 0.28 | 0.13 | 51 |
| apply | 0.664 | 0.6 | 0.15 | 0.28 | 0.2 | 50 |
| analyse | 0.523 | 0.45 | 0.1 | 0.24 | 0.2 | 50 |

Assumption (to validate with children): higher Bloom level behaves like a harder skill.

## 3. Synthetic data fidelity (vs 771 held-out real sequences of length 30)

Lower gaps are better; discriminator accuracy 0.5 = indistinguishable from real.

| Source | Accuracy gap | Learning-curve MAE | P(c after c) gap | P(c after w) gap | Discriminator acc |
|---|---|---|---|---|---|
| Real (train split) - reference | 0.020 | 0.023 | 0.033 | 0.016 | 0.518 |
| BKT simulator | 0.213 | 0.213 | 0.128 | 0.233 | 0.722 |
| Sequence GAN (WGAN-GP) | 0.020 | 0.025 | 0.018 | 0.003 | 0.485 |

Train-on-synthetic, test-on-real BKT AUC: real_train 0.749, bkt_simulator 0.745, gan 0.749

## 4. Adaptive loop vs fixed and random quizzing (300 simulated students, 40 questions each)

| Grade | Policy | True mastery gain | Estimate error | Cells correctly certified mastered |
|---|---|---|---|---|
| grade_5 | adaptive | 0.050 | 0.219 | 20.03 |
| grade_5 | fixed_order | 0.043 | 0.291 | 18.29 |
| grade_5 | random | 0.042 | 0.293 | 19.54 |
| grade_8 | adaptive | 0.024 | 0.224 | 33.09 |
| grade_8 | fixed_order | 0.019 | 0.295 | 31.06 |
| grade_8 | random | 0.019 | 0.306 | 32.10 |

Simulation evidence only: it shows the loop behaves as designed, not that children learn more.
A pre/post study with real students is still required.