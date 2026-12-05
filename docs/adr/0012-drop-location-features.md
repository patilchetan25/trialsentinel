# ADR-0012: Drop location features from the models

**Status:** Accepted (built).

**Context.** `num_sites`, `n_countries` and `is_us` come from the trial's *current* location list.
39% of WITHDRAWN trials have zero sites, versus 7% of COMPLETED ones: withdrawn trials never enrolled,
so their site list was often never filled in or was removed after the start. That is post-start
information. In LightGBM, `num_sites` became the most important feature (15% of total gain).

Ablation on the 2016–2018 test set (ROC-AUC):

| Model | With location | Without location |
|---|---|---|
| Logistic regression | 0.6025 | 0.5918 |
| LightGBM | 0.6529 | 0.6119 (tuned on validation) |

Location still helped when withdrawn trials were excluded (terminated vs. completed: 0.630 vs 0.603), so
it carries some real signal, but we cannot separate it from the leak without start-day snapshots.

**Decision.** Drop all three from both models via `training.drop_features` in `params.yaml`. The
feature step still builds them, so the "with location" variant can be re-run as a sensitivity check.

**Consequences.** Lower but defensible metrics (~0.04 ROC-AUC for LightGBM). Model comparisons stay fair
(same features for baseline and LightGBM). Roadmap: rebuild start-day site counts from trial history
snapshots, then re-test.
