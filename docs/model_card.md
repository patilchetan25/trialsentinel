# Model Card: TrialSentinel Risk Model

> All numbers below were measured on 2026-11-28 by the DVC pipeline (`dvc repro`) and come from
> `reports/lgbm_metrics.json`, `reports/baseline_metrics.json` and `reports/explain.json`.

## Model details
- **Name / version:** `trialsentinel-risk` v1, alias `@champion` (MLflow Model Registry)
- **Type:** LightGBM binary classifier (189 trees, early stopping on validation ROC-AUC), packaged as an
  MLflow pyfunc that includes its preprocessing (feature order + training categories)
- **Baseline:** logistic regression (one-hot + median imputation with missing flags + scaling)
- **Lineage:** MLflow run `508fda41addd4bf7ba4b4532a563a333`; feature data DVC md5
  `c976da89d553a99bd3ee677fd0e97f77`; settings in `params.yaml` (`lgbm`, `training`)
- **Promotion rule:** a new version becomes champion only if its test ROC-AUC beats the baseline AND the
  current champion (ties are rejected)

## Intended use
Decision support for clinical operations teams: rank phase 2–3 interventional trials by risk of being
terminated or withdrawn, using only information known at the trial's start, and explain the drivers.
A human reviews every flag.

**Not intended for:** automated decisions (e.g. stopping a trial), patient-level decisions, regulatory use.

## Data
ClinicalTrials.gov API v2: interventional, phase 2 / phase 3 / phase 2/3 trials with a final status
(COMPLETED, TERMINATED, WITHDRAWN), start year 1990 or later. See `docs/data.md`.

| Split | Start years | Trials | Failure rate |
|---|---|---|---|
| train | ≤ 2013 | 45,965 | 15.8% |
| validation | 2014–2015 | 7,159 | 19.4% |
| test | 2016–2018 | 10,021 | 21.9% |
| future (not used for training or testing) | ≥ 2019 | 16,062 | 28.6% |

Label: 1 = TERMINATED or WITHDRAWN, 0 = COMPLETED.

**Features (20):** phase, sponsor class, allocation, masking, primary purpose, sex, 8 intervention-type
flags, number of intervention types, number of conditions, min/max eligible age, has-max-age flag,
healthy volunteers. Location features were removed (ADR-0012).

## Metrics (test set, 2016–2018)
| Metric | Baseline (LR) | LightGBM (champion) |
|---|---|---|
| ROC-AUC | 0.5918 | **0.6119** |
| PR-AUC (base rate 0.2185) | 0.2811 | **0.2874** |
| Brier score (lower is better) | 0.1699 | **0.1686** |
| Mean predicted risk vs. real rate | 0.171 vs 0.219 | 0.171 vs 0.219 |

**Ranking value:** the 10% of trials with the highest predicted risk failed 34.4% of the time, versus 9.5%
for the lowest 10% (3.6×).

## Calibration
Trials sorted into 10 equal-size groups by predicted risk (predicted → observed failure rate):

| Group | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 |
|---|---|---|---|---|---|---|---|---|---|---|
| Predicted | 6.5% | 10.8% | 12.8% | 14.4% | 16.0% | 17.5% | 19.2% | 20.8% | 24.5% | 28.9% |
| Observed | 9.5% | 16.3% | 16.6% | 18.1% | 20.9% | 23.5% | 25.0% | 24.6% | 29.9% | 34.4% |

The order is right (risk rises across groups), but every group is **under-predicted by ~3–6 points**.
Cause: prior shift; the model learned on trials with a 15.8% failure rate and is tested on 21.9%.
**Use the scores for ranking, not as exact probabilities**, until the model is recalibrated.

## Explainability (SHAP, test set)
Share of total impact (mean |SHAP|):

| Feature | Share |
|---|---|
| sponsor_class | 18.7% |
| healthy_volunteers | 13.9% |
| phase | 13.0% |
| min_age_years | 12.5% |
| masking | 9.5% |
| max_age_years | 7.6% |
| has_behavioral | 5.2% |
| has_drug | 3.9% |

Direction of the main effects (average SHAP push, with the real failure rate in brackets):
- Sponsor OTHER (universities, hospitals) raises risk (24.4%); INDUSTRY lowers it (19.4%)
- Phase 2 raises risk (25.0%); phase 3 lowers it (17.9%)
- Trials that accept healthy volunteers have much lower risk (11.8% vs 23.1%)
- No masking (open-label) raises risk (25.8%); double masking lowers it (17.2%)

These directions agree with the real failure rates and with domain expectations, which supports trusting
the explanations. Per-trial explanations are available through SHAP (planned `/explain` API endpoint).

## Second model: enrollment duration
- **Name / version:** `trialsentinel-duration` v1, `@champion` (gate: lower test MAE than the median
  baseline and the current champion)
- **Target:** months from start to primary completion, **completed trials only** (59,541). The prediction
  means "how long, *if* the trial completes"; the risk score covers the chance it doesn't.
- **Models:** three LightGBM regressors on log(1 + months): a middle estimate (L2) and 25th / 75th
  percentile quantile models for a "likely" range. Same 20 features and leakage rules as the risk model.

| Metric (test, 2016–2018, 7,824 trials) | Median baseline | LightGBM |
|---|---|---|
| Mean absolute error | 17.66 months | **15.64 months** |
| Median absolute error | — | 11.7 months |
| Within ±6 months | — | 28.7% |
| 50% range: real duration inside | — | **48.0%** (target 50%) |
| 50% range: typical width | — | 26.5 months |

**Caveats:** errors are large (typical ~1 year) because public data lacks recruitment speed, site
performance and funding. Censoring: recently finished trials are the fast ones (median 27.9 months in
train vs 25.0 in test), so newer test sets are biased toward short durations. Present the range, not the
single number. Roadmap: a survival model that also learns from trials still running.

## Limitations and risks
- **Residual leakage:** the API returns each trial's current record; fields such as conditions and
  eligibility can be edited after the start date, and no start-day snapshots are available (ADR-0005).
- **Location features removed:** they carried post-start information for withdrawn trials (ADR-0012);
  the "with location" variant scored 0.65 ROC-AUC but is not used.
- **Censoring:** trials starting after 2018 are excluded from testing because recent finished trials are
  mostly fast failures (ADR-0004).
- **Calibration:** probabilities are too low on newer trials (see above).
- **Label definition:** WITHDRAWN (never enrolled) and TERMINATED (stopped early) are merged into one
  label although their causes differ.
- **Modest performance:** ROC-AUC 0.61 means many high-risk flags will be trials that complete. The model
  supports prioritizing reviews; it does not predict individual outcomes reliably.
- **Public data only:** no sponsor-internal signals (budget, site performance, enrollment progress).
- **No disease or drug identity:** the model uses the number of conditions and the intervention *type*,
  not which disease or which drug. A cancer trial and a migraine trial with the same design get the same
  score. Roadmap: a therapeutic-area feature from condition names.

## Ethical considerations
A high risk score must never stop or deprioritize a trial automatically. It should start a human review
of the specific drivers shown by SHAP. Sponsor type is a strong feature; teams should not read it as a
judgment of any individual sponsor's quality.

## Roadmap
Recalibration on recent trials · start-day snapshots to re-test location features · survival model to
use unfinished trials · separate models for TERMINATED vs WITHDRAWN.
