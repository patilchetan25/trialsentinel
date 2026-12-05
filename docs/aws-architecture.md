# AWS Architecture

> **Status: planned design for deployment (Block 7), not built yet.** The system as it runs today is
> described in [design/as-built.md](design/as-built.md). Several choices here changed during the build; each change is recorded in an ADR
> (see the statuses in the [ADR index](adr/README.md)).

## Principles
1. **Serverless first:** Lambda, Step Functions, DynamoDB, S3, SQS. Nothing runs (or costs) when idle.
2. **No VPC unless needed:** Lambdas outside a VPC reach AWS services and public APIs directly.
   A VPC would need a **NAT Gateway (~$30+/month, always on)** to call ClinicalTrials.gov. This is
   the #1 surprise bill for beginners.
3. **Managed ML where it is cheap:** SageMaker Training Jobs (pay per second), serverless MLflow
   (no extra charge), Model Registry (free). **No always-on SageMaker endpoints.**
4. **Infrastructure as code:** every resource is defined in AWS CDK (Python). No console clicking
   for real resources.
5. **Least privilege:** one IAM role per Lambda with only the permissions it needs.

## Service map
| Layer | Service | Why this one | Alternative we did not pick (and why) |
|---|---|---|---|
| Storage | S3 (versioning on) | Cheap, durable, the standard data lake | EFS (expensive, needs VPC) |
| Catalog / SQL | Glue Data Catalog + Athena | SQL on Parquet, pay per query | Redshift (always on, overkill) |
| Orchestration (data) | Step Functions | Visual retries, error handling, Distributed Map | Airflow / MWAA (~$300+/month) |
| Scheduling | EventBridge Scheduler | Cron in the cloud, free tier | cron on a server |
| Compute (small jobs) | Lambda (container images) | Pay per ms; images allow pandas + pyarrow (zip limit is 250 MB) | EC2 (always on) |
| Compute (training) | SageMaker Training Jobs | Pay per second, logs + metrics built in | EC2 (manual setup) |
| ML pipeline | SageMaker Pipelines | Native ConditionStep for the quality gate; free orchestration | Step Functions (possible, less ML-aware) |
| Tracking | SageMaker serverless MLflow | Standard MLflow API, no server to run, no extra charge | MLflow tracking server (billed per hour) |
| Registry | SageMaker Model Registry | Approval status = our "champion" flag | MLflow registry only |
| API | API Gateway HTTP API | Cheaper and simpler than REST API | ALB (~$16+/month idle) |
| Serving | Lambda + Mangum (FastAPI) | Model is small (LightGBM); scales to zero | SageMaker real-time endpoint (~$80+/month always on) |
| Cache + audit | DynamoDB on-demand | Serverless, TTL deletes old cache rows for free | ElastiCache (needs VPC) / RDS (needs VPC, always on) |
| Async jobs | SQS + Lambda | Decouples slow LLM work; built-in retries + dead-letter queue | Kafka / MSK (overkill) |
| LLM | Amazon Bedrock (Claude) | IAM auth (no API key to leak), audit in CloudTrail | Direct API (key management) |
| Embeddings | Bedrock Titan Text Embeddings V2 | Managed, cheap, configurable dimensions | self-hosted model on GPU |
| Rerank | Bedrock Rerank API | Managed cross-encoder | self-hosted on Lambda (slow cold starts) |
| Vectors | S3 Vectors (GA Dec 2025) | Serverless, pay per use, no cluster | OpenSearch Serverless (~$175+/month minimum) |
| Guardrails | Bedrock Guardrails (contextual grounding) | Managed hallucination check | own LLM-judge only |
| Monitoring | CloudWatch + X-Ray + Lambda Powertools | Native logs, metrics, traces, alarms | Prometheus + Grafana (servers to run) |
| Dashboard | ECS Express Mode (Streamlit container) | AWS's recommended replacement for App Runner (closed to new customers, Apr 2026) | always-on EC2 |
| IaC | AWS CDK (Python) | Same language as the project | Terraform (another language; fine, but AWS-only here) |
| CI/CD | GitHub Actions + OIDC | No long-lived AWS keys in GitHub | CodePipeline (more AWS, less common in job ads) |
| Config / secrets | SSM Parameter Store | Free standard tier | Secrets Manager ($0.40/secret/month; use only if needed) |
| Container images | ECR | Lambda + ECS pull from it | Docker Hub |
| Cost | AWS Budgets | Email alarm before a surprise | none |

## Architecture diagram
```mermaid
flowchart TB
  subgraph Ingest["Data pipeline (monthly)"]
    EB[EventBridge Scheduler] --> SF[Step Functions]
    SF --> L1[Lambda: ingest] --> S3R[(S3 raw)]
    SF --> L2[Lambda: validate] --> S3Q[(S3 quarantine)]
    SF --> L3[Lambda: clean] --> S3P[(S3 processed)]
    S3P --> GL[Glue Catalog] --> ATH[Athena]
  end

  subgraph Train["ML pipeline"]
    S3P --> SMP[SageMaker Pipeline]
    SMP --> TJ[Training Jobs: LR + LightGBM]
    TJ --> MLF[Serverless MLflow]
    TJ --> EV[Evaluate] --> GATE{ConditionStep gate}
    GATE -->|better| REG[(Model Registry: Approved)]
    REG -->|state change event| PF[Lambda: promote] --> SSM[(SSM: champion URI)]
  end

  subgraph Serve["Serving"]
    UI[Streamlit on ECS Express] --> APIGW[API Gateway HTTP API]
    APIGW --> LA[Lambda: API FastAPI + Mangum]
    LA --> SSM
    LA --> DDB[(DynamoDB: cache + audit)]
    LA --> SQS[SQS: report jobs] --> LW[Lambda: report worker]
    LW --> VEC[(S3 Vectors)]
    LW --> BM[(S3: BM25 index)]
    LW --> BR[Bedrock: Rerank + Claude + Guardrails]
    LW --> DDB
  end

  subgraph Mon["Monitoring + CT"]
    LA --> CW[CloudWatch metrics/logs + X-Ray]
    EB2[EventBridge monthly] --> LD[Lambda: drift Evidently] --> CW
    CW -->|PSI alarm| EB3[EventBridge rule] --> SMP
  end
```

## Lambda functions
| Function | Trigger | Memory / timeout | Job |
|---|---|---|---|
| `ingest_fn` | Step Functions | 2 GB / 15 min | Page through the API, write raw Parquet |
| `validate_fn` | Step Functions | 2 GB / 5 min | pandera checks; bad rows → quarantine |
| `clean_fn` | Step Functions | 2 GB / 5 min | Clean + labels → processed |
| `chunk_embed_fn` | Step Functions Distributed Map | 1 GB / 10 min | Embed a batch of chunks, put into S3 Vectors |
| `api_fn` | API Gateway | 1–2 GB / 29 s | FastAPI: predict, explain, health, reports |
| `report_worker_fn` | SQS | 2 GB / 5 min | Retrieve → rerank → Claude → checks → save |
| `promote_fn` | EventBridge (model approved) | 256 MB / 1 min | Update SSM champion parameter |
| `drift_fn` | EventBridge Scheduler | 2 GB / 10 min | Evidently report → S3, PSI metric → CloudWatch |

## Security
- Root account: MFA, never used day to day. Daily work through IAM Identity Center (SSO).
- One IAM role per Lambda; CDK grants (`bucket.grant_read(fn)`) instead of `*` policies.
- S3: block public access, encryption at rest (SSE-S3), versioning on.
- DynamoDB: encryption at rest (default). Point-in-time recovery on the audit table.
- GitHub Actions assumes an IAM role through **OIDC** (short-lived tokens, no stored keys).
- Bedrock uses IAM, so there are no LLM API keys to leak. CloudTrail records every call.
- Public data only; no PHI.

## Cost estimate (development, per month)
Prices change; check the AWS pricing pages before you rely on these numbers.

| Item | Estimate |
|---|---|
| S3 (a few GB) + Athena queries | < $1 |
| Lambda, API Gateway, SQS, Step Functions, EventBridge | ~$0–2 (mostly free tier) |
| DynamoDB on-demand | < $1 |
| SageMaker training (a few short ml.m5.large jobs) | ~$1–5 |
| Serverless MLflow | no additional charge (artifacts stored in S3) |
| Bedrock embeddings (one-time indexing) + S3 Vectors | ~$1–5 |
| Bedrock Claude (reports during development) | ~$2–10 |
| ECR + CloudWatch | ~$1 |
| ECS Express Mode for Streamlit | ~$0 if stopped; run it only for demos |
| **Total** | **~$10–30** |

**Never leave running:** NAT Gateway, SageMaker endpoints, OpenSearch Serverless, ALBs, notebooks.
