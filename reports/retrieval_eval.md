# Retrieval, MMR, KG reranker and conformal routing

Silver queries: 720 (textbook questions/definitions, own page held out). Gold = chapter. 95% bootstrap CIs.

| Variant | Hit@1 | Hit@3 | MRR | Redundancy@3 (lower = more varied pages) |
|---|---|---|---|---|
| BM25 (no filter) | 36.2 [33.1, 39.9] | 50.6 [47.1, 54.2] | 46.8 [43.8, 50.1] | 0.319 |
| BM25 | 44.3 [40.6, 48.1] | 62.1 [58.6, 65.4] | 56.1 [53.0, 59.1] | 0.337 |
| Dense | 54.7 [51.1, 58.2] | 70.8 [67.5, 74.0] | 64.7 [61.8, 67.6] | 0.478 |
| Hybrid (RRF) | 52.2 [48.5, 56.0] | 72.1 [69.0, 75.3] | 64.2 [61.4, 67.1] | 0.412 |
| + Cross-encoder | 60.6 [57.1, 64.0] | 75.3 [72.1, 78.3] | 69.7 [66.7, 72.6] | 0.443 |
| + CE + MMR | 60.6 [57.1, 64.0] | 75.1 [71.9, 78.2] | 69.8 [66.8, 72.7] | 0.412 |
| + CE + KG | 61.5 [58.2, 65.0] | 73.5 [70.3, 76.7] | 69.8 [66.8, 72.6] | 0.457 |
| + CE + KG + MMR | 60.6 [57.1, 64.0] | 75.1 [71.9, 78.2] | 69.8 [66.8, 72.7] | 0.412 |

Corpus KG: 5684 concepts, 92404 co-occurrence edges, 31471 concept-chapter edges over 80 chapters.

## Conformal routing (alpha=0.1, target coverage 90%, T=0.5)

| Grade | n | Coverage (Mondrian) | Coverage (marginal) | Set size | Answer | Clarify | Broad | Refuse |
|---|---|---|---|---|---|---|---|---|
| 3 | 48 | 81.2 | 93.8 | 5.02 | 27.1 | 16.7 | 12.5 | 43.8 |
| 4 | 48 | 93.8 | 81.2 | 22.21 | 0.0 | 6.2 | 56.2 | 37.5 |
| 5 | 48 | 95.8 | 87.5 | 28.77 | 2.1 | 6.2 | 62.5 | 29.2 |
| 6 | 48 | 89.6 | 91.7 | 4.21 | 35.4 | 20.8 | 8.3 | 35.4 |
| 7 | 48 | 87.5 | 89.6 | 7.08 | 25.0 | 29.2 | 25.0 | 20.8 |
| 8 | 48 | 95.8 | 95.8 | 13.67 | 8.3 | 27.1 | 37.5 | 27.1 |
| all | 288 | 90.62 | 89.93 | 13.49 | 16.32 | 17.7 | 33.67 | 32.3 |

Over 20 random splits: coverage 92.0% (Mondrian) vs 90.2% (marginal); worst grade 84.5% vs 79.1%; mean set size 12.57. Per grade: {3: 90.3, 4: 93.0, 5: 90.5, 6: 94.0, 7: 90.8, 8: 93.2}.
alpha=0.2 (target 80%): coverage 76.72%, set size 4.65.

Worst-grade coverage: Mondrian 81.2% vs marginal 81.2%.
Hand-written eval_v2: in-scope not refused 90.0% (n=30), out-of-syllabus refused 100.0% (n=6).
