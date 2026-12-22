# CLIP adapter for textbook figures

2462 NCERT figures with weak captions; split by chapter: 1789 train / 673 test figures (18 unseen chapters). 95% bootstrap CIs.
Adapter: low-rank residual (W = U V^T, rank 8) per modality, symmetric InfoNCE on figure-caption and figure-page-text pairs; chosen on 8 held-out training chapters by caption->figure R@10 + photo->chapter Hit@5: epochs=8 (val 35.3 + 33.5 vs zero-shot 31.2 + 36.2; shipped: True).

| Task | Metric | Zero-shot CLIP | CLIP + adapter |
|---|---|---|---|
| caption->figure | R@1 | 6.1 [4.5, 7.9] | 5.9 [4.3, 7.7] |
| caption->figure | R@5 | 15.2 [12.5, 17.8] | 15.9 [13.2, 18.6] |
| caption->figure | R@10 | 20.4 [17.4, 23.3] | 21.4 [18.4, 24.5] |
| figure->caption | R@1 | 7.1 [5.3, 9.1] | 7.0 [4.9, 8.9] |
| figure->caption | R@5 | 14.7 [12.0, 17.1] | 14.6 [11.7, 17.2] |
| figure->caption | R@10 | 19.3 [16.3, 22.1] | 18.7 [15.8, 21.4] |
| photo->chapter (of 80) | Hit@1 | 12.5 [10.0, 15.0] | 11.3 [8.8, 13.7] |
| photo->chapter (of 80) | Hit@5 | 26.4 [23.0, 30.0] | 33.7 [30.2, 37.4] |
| photo->chapter (of 80) | Hit@10 | 37.9 [34.2, 41.8] | 47.3 [43.4, 51.0] |
