# ADR-0009: Region us-east-1

**Status:** Proposed, for deployment (Block 7).

**Context.** Bedrock model availability and new services (S3 Vectors, serverless MLflow) differ by region.

**Decision.** Deploy everything in `us-east-1`.

**Consequences.** Widest service and model access. Not a data-residency concern: the data is public.
