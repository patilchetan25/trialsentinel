# Model Card: TrialSentinel Risk Model

> Template. Sections marked **TBD** are filled in Block 2 with real, measured numbers only.

## Model details
- Name / version: `trialsentinel-risk` / TBD (SageMaker Model Registry version)
- Type: LightGBM binary classifier (+ LightGBM regressor for enrollment months)
- Baseline: logistic regression
- Training code: git SHA TBD · data version (DVC) TBD · MLflow run TBD

## Intended use
Decision support for clinical operations teams: flag phase 2–3 interventional trials at risk of
termination or withdrawal **at trial start**. A human reviews every flag.

**Not intended for:** automated decisions, patient-level decisions, regulatory use.

## Data
ClinicalTrials.gov API v2, phase 2–3 interventional trials with a final status. See `data.md`.
- Train: start < 2014 · Validation: 2014–2015 · Test: 2016–2018
- Class balance: TBD

## Metrics (chronological test set)
| Metric | Baseline (LR) | LightGBM |
|---|---|---|
| ROC-AUC | TBD | TBD |
| PR-AUC | TBD | TBD |
| Brier score | TBD | TBD |

Slices (ROC-AUC by phase, sponsor class, therapeutic area): TBD

## Explainability
Top global SHAP features: TBD

## Limitations and risks
- **Residual leakage:** the API returns the current record; some fields (sites, conditions) may be
  edited after the start date. No historical snapshots are available (ADR-0005).
- **Censoring:** trials after 2018 are excluded from testing to avoid bias toward fast failures.
- **Label noise:** WITHDRAWN (never enrolled) and TERMINATED (stopped early) are merged; reasons differ.
- **Public data only:** no sponsor-internal signals (budget, site performance).

## Ethical considerations
A high risk score must not be used to stop a trial automatically. It should start a human review.
