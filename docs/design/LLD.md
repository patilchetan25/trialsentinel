# LLD: Low-Level Design

> **Status: planned design for deployment (Block 7), not built yet.** The system as it runs today is
> described in [as-built.md](as-built.md). Several choices here changed during the build; each change is recorded in an ADR
> (see the statuses in the [ADR index](../adr/README.md)).

> LLD = the details inside each box: modules, interfaces, API contracts, database keys, sequences.

## 1. Modules (SOLID)
**SOLID, short version:** each class has one job and depends on interfaces, not concrete tools.
Then we can swap a part (e.g. the LLM provider) without breaking the rest.

Business logic lives in `src/`. Lambda handlers in `src/handlers/` are **thin**: they parse the
event, call the logic, and return. So the same logic runs locally, in tests, and in Lambda.

| Module | Class / function | One job |
|---|---|---|
| `src/ingestion/fetch_trials.py` | `fetch_page`, `fetch_all`, `flatten_study` | API → rows |
| `src/validation/schema.py` | `RawTrialSchema` (pandera) | Types, allowed values, nulls |
| `src/processing/clean.py` | `clean`, `make_labels` | Raw → clean + labels |
| `src/features/build_features.py` | `FeatureBuilder` | Clean row → features. **Same code** in training and serving |
| `src/training/train.py` | `train_baseline`, `train_lgbm` | Fit + log to MLflow |
| `src/evaluation/evaluate.py` | `evaluate`, `shap_summary` | Metrics JSON for the gate |
| `src/serving/model_service.py` | `ModelService` | Load champion from SSM URI; `predict`, `explain` |
| `src/serving/cache.py` | `PredictionCache` | DynamoDB get/put with TTL |
| `src/serving/api.py` | FastAPI `app` | HTTP routes only |
| `src/agent/retrievers.py` | `Retriever` (protocol), `BM25Retriever`, `VectorRetriever`, `HybridRetriever` | Candidate chunks; hybrid = RRF |
| `src/agent/reranker.py` | `BedrockReranker` | Re-order by relevance |
| `src/agent/llm_client.py` | `LLMClient` (protocol), `BedrockClaudeClient` | Prompt → text |
| `src/agent/report_agent.py` | `ReportAgent` | Retrieve → rerank → prompt → report |
| `src/agent/faithfulness.py` | `FaithfulnessChecker` | Citation check + Guardrails grounding |
| `src/common/audit.py` | `AuditRepository` | All DynamoDB audit reads/writes |
| `src/monitoring/drift.py` | `compute_drift` | Evidently report + PSI per feature |
| `src/handlers/*.py` | `handler(event, context)` | One per Lambda function |
| `infra/` | CDK stacks | All AWS resources |

## 2. API contracts
Base URL: API Gateway HTTP API. All bodies are JSON.

**`POST /predict`**: only start-time fields (leakage-safe by design)
```json
{
  "nct_id": "NCT01234567",
  "phase": "PHASE2",
  "conditions": ["Breast Cancer"],
  "intervention_types": ["DRUG"],
  "sponsor_class": "INDUSTRY",
  "start_date": "2017-03-01",
  "planned_enrollment": 120,
  "num_sites": 15,
  "countries": ["United States"],
  "allocation": "RANDOMIZED",
  "masking": "DOUBLE"
}
```
Response `200`:
```json
{
  "request_id": "uuid",
  "risk_score": 0.34,
  "risk_label": "medium",
  "enrollment_months_pred": 22.5,
  "model_version": "trialsentinel-risk/7",
  "out_of_distribution": false,
  "cached": false
}
```

| Endpoint | Purpose | Success |
|---|---|---|
| `POST /predict` | Risk + duration | 200 |
| `POST /explain` | Top SHAP features for this input | 200 |
| `POST /reports` | Start a report job | 202 `{ "job_id": "..." }` |
| `GET /reports/{job_id}` | Status, report, citations | 200 |
| `GET /health` | Model loaded, DynamoDB reachable | 200 / 503 |

Metrics go to CloudWatch through Powertools (Embedded Metric Format), so there is no `/metrics`
endpoint. **EMF** = metrics written as structured log lines; CloudWatch turns them into graphs.

**Error shape:** `{ "error": { "code": "...", "message": "...", "request_id": "..." } }`

| Status | When |
|---|---|
| 422 | Invalid input (e.g. `planned_enrollment: -5`, unknown phase) |
| 404 | Unknown `job_id` |
| 409 | Same idempotency key with a different body |
| 503 | Model not loaded or a dependency is down |

## 3. DynamoDB schema
**Table `ts-cache`** (on-demand, TTL attribute `expires_at`)
| Attribute | Example |
|---|---|
| `pk` | `sha256(features) + "#" + model_version` |
| `response` | the JSON response |
| `expires_at` | epoch seconds, now + 24 h |

**Table `ts-audit`** (on-demand, single-table design, point-in-time recovery on)
| Item | `pk` | `sk` | Other attributes |
|---|---|---|---|
| Prediction | `REQ#<request_id>` | `PRED` | nct_id, input_hash, model_version, risk_score, created_at |
| Report job | `JOB#<job_id>` | `META` | request_id, status, report_text, llm_model, prompt_version, faithfulness, created_at, finished_at |
| Citation | `JOB#<job_id>` | `CITE#<rank:03d>` | source_id, score |

| Index | Partition key | Sort key | Query it serves |
|---|---|---|---|
| GSI1 | `gsi1pk = NCT#<nct_id>` | `created_at` | All predictions for one trial |
| GSI2 | `gsi2pk = STATUS#<status>` | `created_at` | Find stuck or failed jobs |

**Single-table design** = several entity types in one table, grouped by key prefixes. One query on
`pk = JOB#123` returns the job **and** all its citations, which replaces a SQL join.
A daily DynamoDB export to S3 lets us run SQL on the audit log with Athena.

**Table `ts-idempotency`**: managed by Powertools (prevents double processing of the same request).

## 4. Design patterns
| Pattern | Where | Why |
|---|---|---|
| Thin handler | `src/handlers/` | Logic is testable without AWS |
| Strategy | `Retriever` implementations | Swap BM25 / vector / hybrid freely |
| Adapter | `LLMClient` | One interface over the Bedrock API |
| Repository | `AuditRepository` | All DynamoDB code in one place; easy to fake in tests |
| Cache-aside | `PredictionCache` | Check cache → on a miss compute and store |
| Dependency injection | FastAPI `Depends()` | Tests pass fake services |
| Load once per container | module-level model load | The model loads once per cold start, not per request |
| Queue-based load leveling | SQS before the report worker | Bursts wait in the queue; Bedrock is not overloaded |

## 5. Sequences
**Predict**
```mermaid
sequenceDiagram
  participant U as Streamlit
  participant G as API Gateway
  participant A as api_fn
  participant C as DynamoDB ts-cache
  participant M as ModelService
  participant D as DynamoDB ts-audit
  U->>G: POST /predict
  G->>A: event
  A->>A: validate (pydantic) → 422 if bad
  A->>M: FeatureBuilder.build(input)
  A->>C: GetItem(hash#version)
  alt hit
    C-->>A: response
  else miss
    A->>M: predict(features)
    A->>C: PutItem (expires_at = +24h)
  end
  A->>D: PutItem REQ#id / PRED
  A-->>U: 200 {risk_score, model_version, cached}
```

**Report**
```mermaid
sequenceDiagram
  participant U as Streamlit
  participant A as api_fn
  participant Q as SQS
  participant W as report_worker_fn
  participant R as HybridRetriever
  participant B as Bedrock
  participant D as DynamoDB ts-audit
  U->>A: POST /reports
  A->>D: PutItem JOB#id / META (pending)
  A->>Q: SendMessage(job_id)
  A-->>U: 202 {job_id}
  Q->>W: message
  W->>R: search (exclude same trial and newer trials)
  R-->>W: top 50 via RRF (BM25 + S3 Vectors)
  W->>B: Rerank → top 8
  W->>B: Claude (numbered sources, cite-only prompt)
  W->>B: Guardrails grounding check
  W->>W: citation ids ⊂ retrieved ids?
  W->>D: Update META + Put CITE# items
  U->>A: GET /reports/{job_id}
  A-->>U: status + report + citations
```

**Promotion**
```mermaid
sequenceDiagram
  participant P as SageMaker Pipeline
  participant R as Model Registry
  participant E as EventBridge
  participant F as promote_fn
  participant S as SSM
  P->>P: evaluate → ConditionStep (beats baseline AND champion?)
  P->>R: RegisterModel (Approved)
  R->>E: Model Package State Change
  E->>F: event
  F->>S: put /trialsentinel/champion/model_uri
  Note over F,S: New api_fn containers load the new model.<br/>Cache keys include the version, so no stale scores.
```

## 6. Edge cases and validation
| Edge case | Handling |
|---|---|
| Phase `PHASE2/PHASE3` | Its own category |
| Missing start date | Dropped from training (can't place it in time); 422 in the API |
| `planned_enrollment` 0 or huge | pydantic range 1–100,000 |
| Unknown category | Mapped to `OTHER`, never a crash |
| Start date after training data | Prediction + `out_of_distribution: true` |
| **Retrieval leakage** | Exclude the queried trial and any trial that started after it |
| Zero retrieval results | Report says "not enough evidence"; never invents |
| Claim without a valid citation | `failed_faithfulness` |
| Model upgraded | Version in cache key → no stale scores |
| Duplicate request (retry) | Powertools idempotency returns the first response |
| SQS message processed twice | Worker checks job status first; `done` → skip |
| API pagination breaks mid-run | Step Functions retries the page; raw is written only at the end |
