# MLOps

> **MLOps** = running ML like software: versioned, tested, automated, monitored.

## Target maturity
- **Level 1:** notebooks and manual steps. (Where most portfolio projects stop.)
- **Level 2 (our target):** automated pipeline with data validation, model validation, a registry
  gate, and retraining triggered by schedule or drift.
- **Level 3 (partial):** CI/CD builds, tests and deploys pipelines and the API automatically.

## Tool map
| Lifecycle step | Tool | What it gives us |
|---|---|---|
| Code versioning | Git + GitHub | History, pull requests |
| Data versioning | DVC (S3 remote) + S3 versioning | Every model points to an exact data snapshot |
| Environment | uv + pinned `requirements.txt` + Docker images in ECR | Same packages everywhere |
| Config | `params.yaml` | All dates, thresholds, hyperparameters in one place |
| Data validation | pandera | Schema + value checks; bad rows → quarantine |
| Orchestration (data) | Step Functions + EventBridge | Scheduled, retried, observable |
| Orchestration (ML) | SageMaker Pipelines | Train → evaluate → gate → register |
| Experiment tracking | SageMaker serverless MLflow | Params, metrics, artifacts, git SHA per run |
| Model registry | SageMaker Model Registry | Versions + approval status |
| Explainability | SHAP | Global + per-prediction explanations |
| Serving | Lambda + API Gateway | Scales to zero |
| Monitoring | CloudWatch, X-Ray, Lambda Powertools | Latency, errors, traces, custom metrics |
| Drift | Evidently (in Lambda) | PSI / KS per feature, HTML report in S3 |
| RAG evaluation | golden set + Bedrock Guardrails + citation check | Faithfulness score in CI |
| IaC | AWS CDK (Python) | Reproducible infrastructure |
| CI/CD | GitHub Actions + OIDC | Test, build, deploy on every push |
| Testing | pytest + moto | Fast tests with fake AWS |

## Experiment tracking: what every run logs
git SHA · data version (DVC hash) · `params.yaml` · random seed · feature list in order ·
metrics (ROC-AUC, PR-AUC, Brier, per-slice) · model artifact · SHAP summary plot.

## Quality gate (registry promotion)
A new model is registered as **Approved** only if, on the chronological test set:
1. ROC-AUC > logistic regression baseline, **and**
2. ROC-AUC > current Approved (champion) model, **and**
3. the leakage test passed and no slice (phase, sponsor class) has ROC-AUC < 0.6.

Implemented as a SageMaker Pipelines **ConditionStep**. If it fails, the model is registered as
`Rejected` with its metrics, so we can see why.

## CI/CD (`.github/workflows/ci.yml`)
| Trigger | Jobs |
|---|---|
| Pull request | ruff lint → pytest (moto, fixture data) → leakage test → `cdk synth` |
| Push to `main` | all of the above → build Lambda images → push ECR → `cdk deploy` → smoke test `GET /health` → update the SageMaker Pipeline definition |
| Push to `main` (agent code changed) | RAG golden-set eval; fail if faithfulness < 0.85 |

GitHub assumes an AWS role through **OIDC**: short-lived credentials, no AWS keys stored in GitHub.

## Continuous training (CT)
```
EventBridge monthly → data pipeline → drift_fn (Evidently)
   → PSI > 0.2 on a key feature? → CloudWatch alarm → EventBridge → SageMaker Pipeline
   → gate → Approved? → promote_fn → SSM champion → new Lambdas use the new model
```
Also: a scheduled retrain every 3 months even without drift (labels arrive slowly: trials take years).

## Monitoring layers
| Layer | Metrics | Where |
|---|---|---|
| System | p50/p95/p99 latency, errors, throttles, cold starts, cache hit ratio | CloudWatch + X-Ray |
| Correctness | prediction distribution, NaN inputs, `out_of_distribution` rate | Powertools custom metrics |
| Data | PSI per feature vs training baseline | `drift_fn` → CloudWatch |
| Agent | faithfulness rate, zero-result rate, Bedrock errors, tokens per report | custom metrics |
| Business (simulated) | share of high-risk flags reviewed | dashboard |

Alarms: API 5xx > 1% (5 min), p99 > 1 s, DLQ messages > 0, PSI > 0.2, monthly cost > budget.
Every alarm links to a runbook in `docs/runbooks/`.

## ML Test Score (readiness)
Each check: 0.5 if manual, 1.0 if automated. **Overall = the lowest category.**

| Category | Planned checks | Now |
|---|---|---|
| Data tests | schema (pandera), leakage test, quarantine rate | 0 |
| Model tests | baseline gate, slice metrics, calibration, staleness | 0 |
| Infrastructure tests | train-serve parity, reproducible training, API tests, `cdk synth` | 0 |
| Monitoring | drift, latency/error alarms, prediction distribution | 0 |
| **Overall** | | **0**. Target at the end: **≥ 3** |

## What is simulated or simplified (honest list)
- No real users, so no A/B test or canary; we use a shadow-mode script instead
- No historical snapshots of trials (residual leakage, ADR-0005)
- Single AWS account and environment (`dev`); a real team would have dev/staging/prod accounts
- Airflow not used (Step Functions + SageMaker Pipelines cover orchestration)
