# ADR-0002: AWS serverless first

**Status:** Accepted; deployment in progress (ADR-0021). Development ran locally first (ADR-0019).

**Context.** The target role uses cloud MLOps. The project is solo, with a budget of ≤ $30/month.

**Decision.** Use managed, pay-per-use AWS services (Lambda, Step Functions, S3, DynamoDB, SQS,
Bedrock, SageMaker Training Jobs). No VPC. No always-on compute (endpoints, NAT Gateway, ALB,
OpenSearch Serverless).

**Consequences.** Near-zero idle cost and strong AWS resume value. Costs: cold starts, AWS lock-in,
more infrastructure to learn, and some limits (Lambda 15 min, API Gateway 29 s), which we design
around (Step Functions, SQS).
