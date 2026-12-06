# TrialSentinel

[![CI](https://github.com/patilchetan25/trialsentinel/actions/workflows/ci.yml/badge.svg)](https://github.com/patilchetan25/trialsentinel/actions/workflows/ci.yml)

**Live demo: [trialsentinel.streamlit.app](https://trialsentinel.streamlit.app/)**

Early risk signals for phase 2–3 clinical trials. For a planned trial, TrialSentinel estimates how likely it is to
be **terminated or withdrawn** and how long it will take if it completes, explains **why** with SHAP, and writes a
short **evidence report** in which every claim cites an earlier, similar trial or the model's numbers.

It is **decision support**: it gives a clinical team a second look at a design, and a human makes every decision.
An independent portfolio project built on public ClinicalTrials.gov data only.

## Try the demo
1. **Describe the planned trial** (phase, sponsor, design, conditions, ages) and click **Assess risk**: the failure
   risk, the likely duration and the factors behind the score appear in about a second.
2. **Write evidence report**: give a title and a short description that name the disease and the drug. The report
   is a queued job and takes about 1–3 minutes (the first one after a quiet period is the slowest); the page shows its
   status, and its link (`?job=...`) can be bookmarked to come back later.
3. The report lists similar earlier trials and what happened to them, with a link to each source trial, a citation
   check and a faithfulness score from a separate judge model.

The demo runs on free tiers: at most 20 reports per day and two at a time. When the free judge model is busy, a report
arrives without a faithfulness score and says so.

## What it does
- **Risk and duration models.** LightGBM models trained only on information known on a trial's start day, evaluated
  on later trials than they were trained on, and promoted only through a registry gate.
- **Explanations.** The top factors behind each score (SHAP), plus a calibration check and a model card.
- **Cited evidence reports.** Hybrid search over 79,207 earlier trials (keywords + meaning, reranked), then an LLM
  writes a report that a rule-based check and a separate judge model verify claim by claim. Every report is audited.
- **Production practices.** DVC pipeline with an S3 remote, MLflow tracking and registry, serverless deployment on AWS
  with Terraform, asynchronous report jobs, lineage in every answer, drift monitoring, and CI on every pull request.

## Architecture (deployed)
```mermaid
flowchart LR
  UI[Streamlit Community Cloud<br/>dashboard] -- token --> GW[API Gateway<br/>rate limits]
  GW --> API[Lambda: risk API<br/>FastAPI + LightGBM]
  API -- POST /reports --> Q[SQS queue<br/>+ dead-letter queue]
  API <--> DB[(DynamoDB<br/>report jobs)]
  Q --> W[Lambda: worker<br/>hybrid search + ONNX reranker<br/>+ LangGraph + Gemini]
  W -- risk + factors --> GW
  W --> DB
  W --> AUD[(S3<br/>audit log)]
  S3[(S3: models, documents<br/>DVC remote)] --> API
  S3 --> W
  SSM[(SSM: secrets)] --> API
  SSM --> W
```
- **Two Lambdas**: the risk API answers in about 0.3 s; reports take minutes, so they run as **queued jobs** (`202` +
  job ID, then polling), with retries and a dead-letter queue. LightGBM and the search models live in separate images.
- **Images hold code, S3 holds artifacts**: a new model is a new S3 folder, not a new image, and every answer carries
  its **lineage** (git commit, data version, model version).
- **Everything is Terraform** ([infra/](infra/)), with remote state, least-privilege IAM per function, secrets in SSM,
  and a project budget alarm. Deploy steps: [docs/runbooks/deploy.md](docs/runbooks/deploy.md).

The same images run locally with Docker. Design details: [docs/design/as-built.md](docs/design/as-built.md).

## Results
Test set: trials that started in 2016–2018; the models were trained on trials that started up to 2013.

| | Result |
|---|---|
| Failure risk (LightGBM) | ROC-AUC **0.612** vs 0.592 for logistic regression; PR-AUC 0.287 (base rate 0.219) |
| Risk ranking | the top 10% of scores fail 34.4% of the time, the bottom 10% 9.5% |
| Duration if completed | MAE **15.6** months vs 17.7 for the median baseline; the "likely" 50% range covers 48% |
| Evidence reports (3-trial evaluation) | citation check 100%, faithfulness 0.85, 6 of 6 planted false claims caught by the judge |
| Drift (2019+ vs training trials) | 2 of 20 features drifted (registration practice changed), below the retrain threshold |

**How to read this.** The risk model is a modest early-warning signal, not an oracle: much of what decides a trial's
fate (funding, recruitment, interim results) is unknown on its start day. Removing location features cost about
0.04 ROC-AUC (0.653 → 0.612) on purpose, because they likely contain information recorded after the start
([ADR-0012](docs/adr/0012-drop-location-features.md)). The full 20-trial agent evaluation is still pending.

**In the cloud (measured):**
| | Result |
|---|---|
| `/predict`, warm | about 0.3 s, identical scores to the laptop (18 of 18 test trials) |
| Report worker image | 763 → 430 MB after replacing PyTorch with ONNX Runtime (identical vectors and rankings) |
| Cold report, first after deployment | about 3 min → 1.5–2.5 min; warm reports about 1 min, mostly waiting for the LLM |
| Reranking 50 candidates | 10.2 → 5.6 s with pre-optimized ONNX graphs (identical scores) |
| Evidence search with a condition | "Leukemias" + a generic description: 0 → 6 of 8 leukemia trials after putting the conditions first |

## Key decisions
| Decision | Why | Record |
|---|---|---|
| Start-time features only | the registry shows today's record, not the start-day one: anything later is leakage | [0003](docs/adr/0003-leakage-policy.md) |
| Chronological, censoring-aware split | random splits leak the future; recent finished trials are biased toward fast failures | [0004](docs/adr/0004-censoring-aware-chronological-split.md) |
| A model is promoted only if it beats the baseline and the champion | promotion enforced by code, not memory | [0019](docs/adr/0019-local-first-dvc-and-mlflow-gate.md) |
| Two services over HTTP | OpenMP conflict; failure isolation; independent scaling | [0016](docs/adr/0016-two-services-over-http.md) |
| In-memory hybrid retrieval, leakage filter before ranking | 79k documents fit in memory; only earlier trials may be evidence | [0017](docs/adr/0017-in-memory-hybrid-retrieval.md) |
| A separate, stronger LLM judges each claim | a model grading itself misses its own mistakes; the judge is tested with planted false claims | [0015](docs/adr/0015-gemini-free-tier-with-separate-judge.md) |
| Own PSI drift check | Evidently fails with pandas 3; sixty tested lines instead of downgrading the stack | [0018](docs/adr/0018-psi-drift-instead-of-evidently.md) |
| Terraform for all infrastructure | reviewable plans, remote state with locking, secrets never in code or state | [0020](docs/adr/0020-terraform-for-infrastructure.md) |
| Serverless serving with asynchronous reports | about $1 a month, scale to zero; reports outlast API Gateway's 29 s limit | [0021](docs/adr/0021-deployment-architecture.md) |
| ONNX Runtime instead of PyTorch for the search models | same numbers, a much smaller worker and faster cold start; measured before switching | [0022](docs/adr/0022-onnx-runtime-for-search-models.md) |

All decisions, including the ones replaced during the build: [docs/adr](docs/adr/README.md).

## Run it locally
Requirements: Python 3.11 ([uv](https://docs.astral.sh/uv/)), and on macOS `brew install libomp` (for LightGBM).
```bash
uv venv --python 3.11 .venv && source .venv/bin/activate
uv pip install -r requirements.txt       # requirements.lock pins the exact Linux versions used in CI
echo "GOOGLE_API_KEY=your-key" > .env    # Gemini key for the reports (free tier works); never commit it
dvc repro                                # download trials, validate, train, gate, export, embed documents
```
The first `dvc repro` downloads about 90,000 trials and two small models and takes a while; later runs only redo
stages whose inputs changed. Then start the three processes, one per terminal:
```bash
uvicorn src.serving.app:app --port 8000      # risk API      (docs at http://127.0.0.1:8000/docs)
uvicorn src.agent.service:app --port 8001    # agent service (needs the risk API)
streamlit run app/streamlit_app.py           # dashboard     (http://localhost:8501)
```
Example request:
```bash
curl -X POST http://127.0.0.1:8000/predict -H "Content-Type: application/json" -d '{"phase":"PHASE2",
  "sponsor_class":"INDUSTRY","allocation":"RANDOMIZED","masking":"DOUBLE","primary_purpose":"TREATMENT",
  "sex":"ALL","intervention_types":["DRUG"],"conditions":["Type 2 Diabetes"],"min_age_years":18,
  "max_age_years":75,"healthy_volunteers":false}'
```

### Run it with your own LLM key (Docker)
The public demo uses the project's key with a daily limit. To use your own Gemini key, run both services on your
machine: the key stays in your `.env` file and never leaves your computer.
```bash
echo "GOOGLE_API_KEY=your-key" > .env
dvc repro                    # downloads public data and builds models (no AWS account needed)
docker compose up --build    # risk API on :8000, agent service on :8001
streamlit run app/streamlit_app.py
```

### Deploy your own copy to AWS
Terraform in [infra/](infra/) creates everything (state bucket, budget alarm, ECR, Lambdas, API Gateway, SQS,
DynamoDB, IAM). The step-by-step guide, including the smoke test and rollback, is
[docs/runbooks/deploy.md](docs/runbooks/deploy.md).

## Tests and CI
`pytest` runs 112 tests: leakage rules, input contracts, train-serve parity, the registry gate, retrieval and its
leakage filter, ONNX parity with the stored vectors, the agent's retry loop and tools (with fake LLMs), the async job
flow and worker (with fake AWS clients), the API token, the dashboard (Streamlit AppTest) and drift detection. CI runs
lint, a format check and the tests on every pull request, and `main` only accepts green pull requests. Tests that need
the data and models skip in CI and run locally after `dvc repro` or `dvc pull`.

## Project structure
```
src/ingestion   download trials        src/training    baseline, LightGBM, registry gate
src/validation  pandera checks         src/evaluation  metrics, SHAP, calibration
src/processing  cleaning, labels       src/serving     risk API, report jobs, publishing to S3
src/features    leakage-safe features  src/agent       retrieval, ONNX models, report graph, judge, worker
src/monitoring  drift (PSI), retrain   app/            Streamlit dashboard
docker/         api and worker images  infra/          Terraform (bootstrap + live)
docs/           design, ADRs, model card, runbooks
```

## Limitations
- Trial records can be edited after the start, and the registry keeps no start-day snapshots, so some leakage may
  remain ([ADR-0005](docs/adr/0005-residual-leakage-no-snapshots.md)).
- The demo runs on free LLM tiers: reports take 1–3 minutes, and the judge is sometimes unavailable.
- The first report after a quiet period is slow (cold start); loading the search models from the image is the
  largest remaining part.
- One environment, no user accounts; the dashboard is public with a daily report limit.

## Roadmap
1. Faster cold starts: load the search models from S3 like the data (measured: 154 MB from S3 in 1.4 s).
2. CI/CD with GitHub OIDC: Terraform plans on pull requests, deployment and a smoke test on merge.
3. Monthly retraining on Fargate (Step Functions), behind data validation, the metric gate and human approval.
4. Observability: alarms on errors, latency and the dead-letter queue; scheduled drift checks.
5. Run the full 20-trial agent evaluation; add a second LLM provider (Amazon Bedrock) as the judge.

## Data and disclaimer
Data comes from the public [ClinicalTrials.gov API](https://clinicaltrials.gov/data-api/api). This project is not
affiliated with ClinicalTrials.gov or any company, and its output is not medical or regulatory advice.
