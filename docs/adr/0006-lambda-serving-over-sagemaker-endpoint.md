# ADR-0006: Serve with Lambda, not a SageMaker endpoint

**Status:** Accepted; deployment in progress (ADR-0021). Locally the API runs as FastAPI (ADR-0016); on AWS the same image runs on Lambda (ADR-0014).

**Context.** A real-time SageMaker endpoint runs 24/7 (~$80+/month for a small instance). Our
LightGBM model is a few MB and traffic is ~1 req/s.

**Decision.** Package FastAPI + the model in a Lambda container image (Mangum adapter) behind
API Gateway HTTP API. The model URI comes from SSM (the current champion).

**Consequences.** $0 when idle. Cold start ~1–3 s (provisioned concurrency during demos only).
If the model grows large or needs a GPU, move to SageMaker Serverless Inference or an endpoint.
