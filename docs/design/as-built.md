# As built: the system today

> **Status:** describes the code on `main` as of December 2026. Everything here runs and was verified
> locally. The AWS deployment design is in [HLD.md](HLD.md) (planned, Block 7). Where the build changed the
> original plan, the reason is recorded in an ADR ([index](../adr/README.md)).

## 1. Components
```mermaid
flowchart LR
  CT[(ClinicalTrials.gov<br/>API v2)] --> ING[ingest] --> VAL[validate<br/>pandera + quarantine] --> CLN[clean + labels]
  CLN --> FEAT[leakage-safe features<br/>chronological split]
  FEAT --> BASE[baseline<br/>logistic regression]
  FEAT --> LGBM[LightGBM<br/>risk + duration]
  BASE --> GATE{registry gate<br/>MLflow @champion}
  LGBM --> GATE
  GATE --> EXP[export<br/>LightGBM text + meta]
  EXP --> RISK[Risk API :8000<br/>FastAPI + LightGBM]
  CT --> TXT[trial texts] --> DOCS[(documents +<br/>embeddings)]
  DOCS --> AGENT[Agent service :8001<br/>retrieval + LangGraph + Gemini]
  AGENT -- HTTP --> RISK
  AGENT --> AUDIT[(audit log<br/>JSONL)]
  UI[Streamlit :8501] --> RISK
  UI --> AGENT
  FEAT --> DRIFT[drift: PSI] --> RT[retrain script] --> GATE
```
Every box on the left is a DVC stage (`dvc.yaml`); `dvc repro` reruns only what changed. The three boxes on the
right are long-running processes started with `uvicorn` / `streamlit`.

## 2. Where each part lives
| Part | Code | Output |
|---|---|---|
| Ingestion | `src/ingestion/fetch_trials.py` | `data/raw/trials.parquet` (90,754 trials) |
| Validation | `src/validation/` (pandera) | validated rows + `data/quarantine/` |
| Cleaning + labels | `src/processing/clean.py` | 79,207 phase 2–3 trials with a final status, 19.5% failed |
| Features + split | `src/features/build_features.py` | 20 start-time features; train ≤2013, val 2014–15, test 2016–18, future 2019+ |
| Models | `src/training/` | logistic baseline, LightGBM risk model, 3 LightGBM duration models (median + 25/75% quantiles) |
| Registry gate | `src/training/promote.py` | `@champion` alias in MLflow only if the candidate beats baseline and champion |
| Explainability | `src/evaluation/explain.py` | SHAP summary, calibration, [model card](../model_card.md) |
| Serving | `src/serving/` | `/health`, `/options`, `/predict`, `/explain` |
| Agent | `src/agent/` | retrieval, reranker, report graph (workflow or agent mode), judge, evaluation harness, `/report` service |
| Monitoring | `src/monitoring/` | `reports/drift.json` + `.html`; retrain script |
| Dashboard | `app/` | Streamlit page |
| CI | `.github/workflows/ci.yml` | ruff + pytest on every pull request; `main` protected |

## 3. Flows
**A. Predict.** Dashboard or client → `POST /predict` → strict pydantic contract (allowed values, no unknown
fields) → the same feature logic as training (parity-tested on 10,021 trials) → LightGBM risk score + duration range.
`/explain` adds the top SHAP factors.

**B. Report.** `POST /report` (agent service) → hybrid search over earlier trials only (BM25 + embeddings, RRF) →
cross-encoder rerank to 8 → risk API over HTTP → Gemini writes a report where every bullet cites a trial ID or
`[MODEL]` → rule-based citation check (one rewrite with feedback if it fails) → a stronger judge model grades each
claim against its cited sources → one JSONL audit line; the response returns its `request_id`. In agent mode the LLM
chooses its own searches through three tools whose rules (leakage cutoff, trial inputs) are fixed in code.

**C. Train and promote.** `dvc repro` → baseline and LightGBM runs logged to MLflow → the gate moves `@champion`
only for a better model → export writes plain LightGBM files → restart the risk API to serve them.

**D. Drift and retrain.** The `drift` stage compares feature distributions (PSI) of the newest trials with the
training trials → `retrain_recommended` if ≥ 30% of features drift → `python -m src.monitoring.retrain` reruns the
training chain (optionally with fresh data); the gate still decides.

**E. Change.** Branch → pull request → CI (ruff, format check, pytest from a pinned lock file) → merge only when green.

## 4. Results (test set 2016–2018 unless noted)
| What | Result |
|---|---|
| Risk model | ROC-AUC 0.612 vs 0.592 baseline; PR-AUC 0.287 (base rate 0.219); Brier 0.169 |
| Duration model | MAE 15.6 vs 17.7 months (median baseline); the 50% range covers 48.0% |
| Retrieval | 50 candidates → 8 in ~1 s; the leakage filter is unit-tested |
| Report quality | 3-trial evaluation: citation pass 100%, faithfulness 0.852, 6/6 planted false claims caught; the full 20-trial run is pending (free-tier quota) |
| Drift | 2 of 20 features drifted (masking 0.31, allocation 0.25), below the 30% retrain rule |
| Tests | 78 locally; 53 in CI (25 need DVC artifacts and skip there) |

The risk model is a modest early-warning signal, not a precise predictor: outcomes depend on many things unknown at
the start (funding, recruitment, results).

## 5. What changed from the AWS plan, and why
| Planned (HLD) | Built | Why | ADR |
|---|---|---|---|
| Lambda + API Gateway | FastAPI, two services | local first; OpenMP conflict forced two processes | 0016, 0019 |
| SageMaker Pipelines + Registry | DVC + MLflow `@champion` gate | same gate, no cloud cost while learning | 0019 |
| S3 Vectors + Bedrock embeddings and rerank | in-memory BM25 + MiniLM + RRF + local cross-encoder | 79k documents fit in memory; filter before ranking | 0017 |
| Bedrock (Claude) + Guardrails | Gemini free tier, separate judge model | no LLM budget; new-account Bedrock quota | 0015 |
| DynamoDB cache + audit | JSONL audit log, no cache | not needed locally; planned for deployment | 0007 |
| Evidently in Lambda | own PSI as a DVC stage | Evidently fails with pandas 3 | 0018 |
| Async reports (SQS, polling) | synchronous `/report` (~30–110 s) | simple first version; a job queue is the production fix | — |

## 6. Failure behavior
| Failure | Behavior |
|---|---|
| Invalid input | 422 with the field and the reason (shared contract in both services) |
| Unknown trial ID | 404; malformed ID 422 |
| Risk API down | agent service answers 503 within seconds; dashboard shows a message |
| LLM quota exhausted | 503 "LLM quota exhausted"; the writer has a fallback model |
| Judge fails | the report is kept; the error is stored in the audit log |
| Report breaks citation rules | one rewrite with the broken rules as feedback; result logged either way |
| Agent loops on tools | step limit (6 rounds), then it must write without tools |
| Worse new model | the gate keeps the old champion |

## 7. Known limits
- Reports are synchronous and slow on the free tier; no authentication; everything runs on one machine.
- No DVC remote, so CI tests code but not data or models.
- No snapshots of trial records at their start date (residual leakage, ADR-0005).
- The agent evaluation has run on 3 trials, not the full golden set.

## 8. Deployment (in progress)
The cloud design is decided in [ADR-0021](../adr/0021-deployment-architecture.md) and built with Terraform
([ADR-0020](../adr/0020-terraform-for-infrastructure.md)) in phases. Built so far (Phase 1):
| Part | Where |
|---|---|
| Terraform state bucket (versioned, encrypted, private, locked) | `infra/bootstrap/` |
| Alert topic (SNS, email) with a policy that only this account's Budgets may publish | `infra/live/alerts.tf` |
| Monthly budget for resources tagged `project=trialsentinel`, alerts at 80% actual and 100% forecasted | `infra/live/budget.tf` |
Next: the live demo (Phase 2), CI/CD with OIDC (3), scheduled training (4), observability (5).
