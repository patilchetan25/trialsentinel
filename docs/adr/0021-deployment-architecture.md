# ADR-0021: Deployment architecture: serverless serving, async reports, scheduled training

**Status:** Accepted; Phases 1-2 built and live (state, alerts, budget; serving, async reports, public demo). Phases 3-5 (CI/CD, scheduled training, observability) planned.

**Context.** The system runs locally (ADR-0019). Deployment must give a public demo link, retrain on new data
without manual steps, keep every prediction traceable, cost about a dollar a month at demo traffic, and keep the
LightGBM and PyTorch processes apart (ADR-0016). Reports take 30-110 seconds; API Gateway stops a request after 29.

**Decision.**
1. **Serving:** API Gateway HTTP API (rate limits, a token check) in front of a light `api` Lambda (FastAPI +
   LightGBM) for `/health`, `/options`, `/predict`, `/explain`. Both run as container images from ECR (ADR-0014).
2. **Async reports:** `POST /reports` stores a job in DynamoDB and sends a message to SQS, returning `202` with a
   job ID; a `worker` Lambda (the agent, PyTorch) processes it, with retries and a dead-letter queue, and a
   concurrency limit; the client polls `GET /reports/{id}`.
3. **Images hold code; S3 holds artifacts:** models, documents and embeddings are DVC-tracked in S3 and loaded
   at cold start; an SSM parameter points to the current champion, so a new model or a rollback needs no new image.
4. **Traceability:** every response carries the model version, git commit and data version; every prediction and
   report is written to a versioned S3 audit log.
5. **Continuous training:** a monthly EventBridge schedule starts a Step Functions workflow that runs the existing
   `dvc repro` pipeline in a Fargate task (no 15-minute limit), embeds only new or changed documents, and opens a
   pull request with the new metrics and model card. Three gates: data validation, the metric gate (ADR-0019), and
   human approval of the pull request. Merging points the champion parameter at the new model.
6. **Delivery and security:** GitHub Actions with OIDC (no stored AWS keys): `terraform plan` and an IaC security
   scan on pull requests; build, image scan, push, apply and a smoke test on merge. Least-privilege IAM per function;
   the Gemini key in SSM.
7. **Observability:** structured logs, X-Ray traces across the services, a CloudWatch dashboard, and alarms
   (errors, latency, dead-letter queue, drift, failed training) to the SNS alert topic; the project budget.
8. **Dashboard:** Streamlit Community Cloud, configured with the API URL and token.

Not used, on purpose: Kubernetes, SageMaker endpoints, streaming, a NAT Gateway (Lambdas run outside a VPC; the
Fargate task gets a public IP in the default VPC), multiple environments (the modules allow adding one).

**Consequences.** About $1-3 per month, scale to zero, and automatic retraining behind human approval. Costs:
cold starts (the worker loads PyTorch and the documents; the first report after idle time is slower), more moving
parts than a single server, and a polling flow in the dashboard. MLflow's SQLite file is kept in S3 and used by one
training run at a time; a managed MLflow server is the upgrade if training ever runs in parallel.
