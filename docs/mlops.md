# MLOps

> **MLOps** = running ML like software: versioned, tested, automated, monitored.
> This page separates what is **built** (running in the code today) from what is **planned** for deployment
> (Block 7). The system as built: [design/as-built.md](design/as-built.md).

## Maturity
- **Level 1:** notebooks and manual steps.
- **Level 2 (reached locally):** an automated pipeline with data validation, model validation, a registry gate,
  and a drift-based retrain trigger. Scheduling the trigger comes with deployment.
- **Level 3 (partial):** CI tests every change automatically; deployment is scripted (Terraform + a push script)
  but started by hand; automatic deployment with OIDC is planned.

## Tool map
| Lifecycle step | Built now | Planned for deployment |
|---|---|---|
| Code versioning | Git + GitHub, one branch and pull request per step; `main` protected | — |
| Data versioning | DVC (`dvc.lock` hashes every file) with an S3 remote (`dvc push` / `dvc pull`) | CI pulls artifacts through OIDC |
| Environment | uv; `requirements.lock` pins all packages; two Docker images (api, worker) from the same lock | — |
| Config | `params.yaml`: dates, thresholds, hyperparameters, model names | — |
| Infrastructure | Terraform (`infra/`): remote state, least-privilege IAM, secrets in SSM | plans on pull requests |
| Data validation | pandera; bad rows → quarantine | — |
| Orchestration | DVC pipeline (`dvc repro` reruns only changed stages) | scheduled runs |
| Experiment tracking | MLflow (local SQLite): params, metrics, artifacts per run | hosted MLflow |
| Model registry | MLflow registry with a `@champion` alias | — |
| Explainability | SHAP (global + per prediction), calibration | — |
| Serving | Lambda behind API Gateway (risk API) + an SQS-fed worker for reports; same images locally | — |
| Drift | own PSI per feature (DVC stage, JSON metric + HTML) | scheduled check + alert |
| Agent evaluation | golden set of 20 trials, citation check, LLM judge, planted false claims, quality gate | run in CI on agent changes |
| CI | GitHub Actions: ruff lint + format check + pytest | build images + deploy |
| Monitoring | audit record per report in S3, seconds per step and per startup part, budget alarm by email | latency/error metrics and alarms |

## What every training run logs
Parameters, the dropped features, metrics on train/val/test (ROC-AUC, PR-AUC, Brier for risk; MAE and range
coverage for duration), the best iteration and the model with its preprocessing (feature order + training
categories), so serving rebuilds inputs exactly like training. The data version is the DVC hash in `dvc.lock`.

## Quality gate (registry promotion)
A new model gets the `@champion` alias only if, on the chronological test set (2016–2018):
1. it beats the baseline (risk: higher ROC-AUC than logistic regression; duration: lower MAE than the median), **and**
2. it beats the current champion.

Otherwise it is still registered, with its metrics, so the decision is visible (`reports/promotion.json`).
The leakage test runs in CI. A per-slice minimum (for example per phase) is not implemented yet.

## CI (`.github/workflows/ci.yml`)
| Trigger | Jobs |
|---|---|
| Pull request, push to `main` | install from `requirements.lock` → ruff check → ruff format --check → pytest |

A ruleset on `main` requires a pull request and a green CI before merging. Tests that need DVC data or models skip
in CI and are listed in the log (25 of 78); they run locally after `dvc repro`.

## Continuous training
```
dvc repro drift → PSI per feature (newest trials vs training trials)
   → ≥ 30% of features with PSI ≥ 0.25? → retrain_recommended
   → python -m src.monitoring.retrain [--refresh-data] → dvc repro export → gate → champion or not
```
Labels arrive years after a trial starts, so inputs are monitored rather than accuracy. Forcing a retrain on unchanged
data skips every stage and the gate keeps the champion: improvement needs new data.

## Monitoring layers
| Layer | Built now | Planned |
|---|---|---|
| Data | PSI per feature vs training | scheduled, with an alert |
| Agent | per-report citation check, faithfulness score, attempts, tool calls in the audit log; evaluation harness | metrics dashboard |
| System | health endpoints in both services | latency p50/p95/p99, error rate, alarms |
| Correctness | strict input contract rejects unknown values | prediction distribution over time |

## ML Test Score (readiness)
Each check: 0.5 if run manually, 1.0 if automated. **Overall = the weakest category.**

| Category | Checks today | Score |
|---|---|---|
| Data tests | schema validation (pipeline), quarantine (pipeline), leakage test (CI) | 3 |
| Model tests | baseline + champion gate (pipeline), calibration (manual), drift-based staleness (manual) | 2 |
| Infrastructure tests | API and agent tests (CI), train-serve parity (local), reproducible training via DVC + seeds (manual) | 2 |
| Monitoring | drift report (manual), agent evaluation (manual); no latency or error alarms | 1 |
| **Overall** | | **1** (weakest: monitoring) |

The monitoring score rises with deployment: scheduled drift checks, alarms and service metrics.

## What is simulated or simplified (honest list)
- No real users, so no A/B test or canary.
- No historical snapshots of trials (residual leakage, ADR-0005).
- One machine and one environment; a real team would have dev/staging/prod.
- Airflow is not used: the DVC pipeline covers orchestration at this size.
