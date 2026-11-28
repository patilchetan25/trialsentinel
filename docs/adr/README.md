# Architecture Decision Records

Format of each ADR: **Context** (the problem), **Decision** (what we chose), **Consequences** (what it costs us).
Status is Accepted unless noted.

| # | Decision |
|---|---|
| [0001](0001-python-311-via-uv.md) | Python 3.11 via uv |
| [0002](0002-aws-serverless-first.md) | AWS serverless first |
| [0003](0003-leakage-policy.md) | Leakage policy: start-time features only |
| [0004](0004-censoring-aware-chronological-split.md) | Censoring-aware chronological split |
| [0005](0005-residual-leakage-no-snapshots.md) | Accept and document residual leakage |
| [0006](0006-lambda-serving-over-sagemaker-endpoint.md) | Serve with Lambda, not a SageMaker endpoint |
| [0007](0007-dynamodb-for-cache-and-audit.md) | DynamoDB for cache and audit log |
| [0008](0008-s3-vectors-hybrid-retrieval.md) | S3 Vectors + our own BM25 for hybrid retrieval |
| [0009](0009-region-us-east-1.md) | Region us-east-1 |
| [0010](0010-aws-cdk-python.md) | AWS CDK in Python for infrastructure |
| [0011](0011-sagemaker-pipelines-and-registry.md) | SageMaker Pipelines + Model Registry for the gate |
| [0012](0012-drop-location-features.md) | Drop location features (possible post-start leakage) |
