# HLD: High-Level Design

> **Status: planned design for deployment (Block 7), not built yet.** The system as it runs today is
> described in [as-built.md](as-built.md). Several choices here changed during the build; each change is recorded in an ADR
> (see the statuses in the [ADR index](../adr/README.md)).

> HLD = the boxes and arrows: which components exist and how data moves between them.
> The AWS service details are in [../aws-architecture.md](../aws-architecture.md).

## 1. Requirements
**Functional**
1. Predict failure risk (terminated/withdrawn) and enrollment duration for a trial at start time
2. Explain each prediction (SHAP)
3. Generate a cited risk report from similar past trials (ClinicalTrials.gov only)
4. Log every prediction and report (audit trail)
5. Detect drift, retrain, and promote a new model only if it is better

**Non-functional**
| Need | Target |
|---|---|
| `/predict` latency | p99 < 200 ms warm; cold start < 3 s |
| Report latency | < 30 s (async) |
| Throughput | ~1 req/s demo, 10 req/s peak |
| Cost | ≤ $30/month during development |
| Trust | every claim cited; every prediction logged with the model version |
| Security | least-privilege IAM, encryption at rest, no long-lived keys |

> **p99** = 99% of requests are faster than this. We use p99, not the average, because slow
> outliers are what users remember.
> **Cold start** = the first call to an idle Lambda must load the code and the model, so it is slower.

## 2. Load estimate
- Trials: ~60k rows → Parquet ≈ 50–100 MB. Fits in one Lambda's memory, so **no Spark**.
- RAG corpus: ~90k past trials (one short document each: title, summary, keywords, drug names).
  Vectors at 512 dims × 4 bytes ≈ 400 MB. Fine for S3 Vectors.
- Traffic: ≤ 10 req/s. Lambda concurrency default (1,000) is far above this.
- LLM: ~7k tokens per report; ~100 reports/month during development.

**Conclusion:** small data, high trust. Correctness and traceability matter more than scale.

## 3. Components
```mermaid
flowchart LR
  CT[(ClinicalTrials.gov)] --> DP[Data pipeline<br/>Step Functions + Lambda]
  DP --> LAKE[(S3 data lake)]
  LAKE --> MP[ML pipeline<br/>SageMaker Pipelines]
  MP --> REG[(Model Registry)]
  LAKE --> IX[RAG indexer: trial texts]
  IX --> VEC[(S3 Vectors + BM25)]
  UI[Streamlit] --> API[API<br/>API Gateway + Lambda]
  API --> REG
  API --> DDB[(DynamoDB)]
  API --> Q[SQS] --> AG[Report agent Lambda]
  AG --> VEC
  AG --> BR[Bedrock]
  AG --> DDB
  MON[Drift monitor] --> MP
```

## 4. Data flows
**A. Predict (sync, fast path)**
Streamlit → API Gateway → `api_fn` → validate input → build features → DynamoDB cache lookup →
(miss) champion model predicts → write cache + audit → return score.

**B. Report (async, slow path)**
Streamlit → `POST /reports` → `api_fn` writes a `pending` job to DynamoDB, sends a message to SQS,
returns `202 {job_id}` → `report_worker_fn` retrieves, reranks, calls Claude, runs the checks, saves
→ Streamlit polls `GET /reports/{job_id}`.

**C. Continuous training (offline, event-driven)**
EventBridge monthly → Step Functions refreshes the data → `drift_fn` computes PSI → CloudWatch
alarm if PSI > 0.2 → EventBridge starts the SageMaker Pipeline → the gate approves the model or not →
on approval `promote_fn` updates the SSM champion parameter → new Lambda containers load the new model.

## 5. Trade-offs
| Decision | Choice | Trade-off |
|---|---|---|
| Serving compute | Lambda, not a SageMaker endpoint | $0 when idle; cost = cold starts (~1–3 s) |
| Audit store | DynamoDB, not Postgres | Serverless, no VPC; cost = no SQL joins (single-table design + Athena on S3 exports) |
| Cache | DynamoDB TTL, not Redis | No VPC, no idle cost; cost = ~5–10 ms instead of < 1 ms |
| Reports | Async (SQS) | No API Gateway timeout (29 s); cost = polling + job status |
| Predict | Sync | Fast enough; a queue would be overkill |
| Vectors | S3 Vectors, not OpenSearch | ~100× cheaper idle; cost = no built-in BM25, so we build hybrid search ourselves |
| Data orchestration | Step Functions | Native retries + visual debugging; cost = AWS lock-in |
| Training orchestration | SageMaker Pipelines | ML-aware gate + registry; cost = learning curve |
| Consistency | Cache: eventual. Audit: strong per item | Fine: a stale cache only lasts until TTL or model change |

## 6. Bottlenecks, failures, scaling
**Bottleneck:** the LLM call (seconds) is 100× slower than everything else, so it runs async.

| Failure | Behavior |
|---|---|
| Invalid input | 422 with a clear message (pydantic) |
| ClinicalTrials.gov down / slow | Lambda retries with backoff; Step Functions retries the state; then SNS email |
| Validation fails on many rows | Bad rows go to quarantine; pipeline stops if > 5% fail |
| DynamoDB throttled / down | Skip the cache, still predict; audit write retried |
| Bedrock throttled / timeout | Retry with jitter (max 2); SQS redelivers; after 3 tries → dead-letter queue |
| Report not faithful | Status `failed_faithfulness`, not shown to the user |
| Bad new model | Set the previous model package back to Approved → `promote_fn` → rollback (runbook) |
| Cold start too slow | Provisioned concurrency = 1 during demos only |

**Scaling plan:** Lambda already scales horizontally. Next steps if traffic grows: provisioned
concurrency, DynamoDB auto-scaling is built into on-demand, SageMaker Serverless Inference or a
real-time endpoint if the model becomes large, OpenSearch if hybrid search must scale beyond S3 Vectors.
