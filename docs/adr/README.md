# Architecture Decision Records

Format of each ADR: **Context** (the problem), **Decision** (what we chose), **Consequences** (what it costs us).
Each ADR states its status at the top.

| # | Decision | Status |
|---|---|---|
| [0001](0001-python-311-via-uv.md) | Python 3.11 via uv | Accepted (built) |
| [0002](0002-aws-serverless-first.md) | AWS serverless first | Accepted (deployment in progress) |
| [0003](0003-leakage-policy.md) | Leakage policy: start-time features only | Accepted (built) |
| [0004](0004-censoring-aware-chronological-split.md) | Censoring-aware chronological split | Accepted (built) |
| [0005](0005-residual-leakage-no-snapshots.md) | Accept and document residual leakage | Accepted (built) |
| [0006](0006-lambda-serving-over-sagemaker-endpoint.md) | Serve with Lambda, not a SageMaker endpoint | Accepted (deployment in progress) |
| [0007](0007-dynamodb-for-cache-and-audit.md) | DynamoDB for cache and audit log | Partly superseded by 0021 |
| [0008](0008-s3-vectors-hybrid-retrieval.md) | S3 Vectors + our own BM25 for hybrid retrieval | Superseded by 0017 |
| [0009](0009-region-us-east-1.md) | Region us-east-1 | Accepted (built) |
| [0010](0010-aws-cdk-python.md) | AWS CDK in Python for infrastructure | Superseded by 0020 |
| [0011](0011-sagemaker-pipelines-and-registry.md) | SageMaker Pipelines + Model Registry for the gate | Superseded by 0019 |
| [0012](0012-drop-location-features.md) | Drop location features (possible post-start leakage) | Accepted (built) |
| [0013](0013-no-docker-deployment.md) | Deploy without Docker | Superseded by 0014 |
| [0014](0014-docker-for-serving.md) | Docker for serving: one image, local and on Lambda | Accepted (deployment in progress) |
| [0015](0015-gemini-free-tier-with-separate-judge.md) | Gemini free tier for the agent, with a separate stronger judge | Accepted (built) |
| [0016](0016-two-services-over-http.md) | Two services over HTTP: risk API and agent service | Accepted (built) |
| [0017](0017-in-memory-hybrid-retrieval.md) | In-memory hybrid retrieval (BM25 + embeddings + RRF + cross-encoder) | Accepted (built) |
| [0018](0018-psi-drift-instead-of-evidently.md) | Drift monitoring with our own PSI instead of Evidently | Accepted (built) |
| [0019](0019-local-first-dvc-and-mlflow-gate.md) | Local first: DVC pipelines and an MLflow registry gate | Accepted (built) |
| [0020](0020-terraform-for-infrastructure.md) | Terraform for infrastructure as code | Accepted (built) |
| [0021](0021-deployment-architecture.md) | Deployment: serverless serving, async reports, scheduled training | Accepted (Phases 1-2 built) |
| [0022](0022-onnx-runtime-for-search-models.md) | ONNX Runtime instead of PyTorch for the search models | Accepted (built) |

**Statuses.** *Accepted (built)*: decided and running in the code. *Proposed*: decided for a later phase, not built
yet. *Superseded*: replaced by a later ADR; kept so the reasoning and the change stay visible.
