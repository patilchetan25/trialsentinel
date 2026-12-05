# ADR-0019: Local first: DVC pipelines and an MLflow registry gate

**Status:** Accepted (built). Supersedes ADR-0011; the AWS services in ADR-0002, 0006, 0007, 0009 and 0010 move to
the deployment phase.

**Context.** The original plan built everything on AWS from the start (Step Functions, SageMaker Pipelines and
Registry, Lambda, DynamoDB). Learning ML engineering, getting results and keeping costs at zero mattered more early
on than cloud infrastructure, and every piece can be moved to the cloud later.

**Decision.** Build and verify everything locally first. DVC runs the pipeline (ingest → validate → clean → features
→ train → promote → export, plus documents and drift) and versions the data and models through `dvc.lock`. MLflow
(local SQLite) tracks runs and holds the model registry: a new version gets the `@champion` alias only if its test
score beats the baseline and the current champion (`src/training/promote.py`). The champion is exported to plain
LightGBM text files for serving. Deployment (Docker, AWS) is the last phase.

**Consequences.** Fast iteration, no cloud cost, and a gate enforced by code. Costs: no DVC remote yet, so CI can't
pull data or models (25 artifact tests skip in CI); scheduling, alarms and hosted services wait for deployment.
