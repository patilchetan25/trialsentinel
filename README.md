# TrialSentinel

[![CI](https://github.com/patilchetan25/trialsentinel/actions/workflows/ci.yml/badge.svg)](https://github.com/patilchetan25/trialsentinel/actions/workflows/ci.yml)

Early risk signals for phase 2–3 clinical trials. For a planned trial, TrialSentinel estimates how likely it is to
be **terminated or withdrawn** and how long it will take if it completes, explains **why** with SHAP, and writes a
short **evidence report** in which every claim cites an earlier, similar trial or the model's numbers.

It is **decision support**: it gives a clinical team a second look at a design, and a human makes every decision.
An independent portfolio project built on public ClinicalTrials.gov data only.

## What it does
- **Risk and duration models.** LightGBM models trained only on information known on a trial's start day, evaluated
  on later trials than they were trained on, and promoted only through a registry gate.
- **Explanations.** The top factors behind each score (SHAP), plus a calibration check and a model card.
- **Cited evidence reports.** Hybrid search over 79,207 earlier trials (keywords + meaning, reranked), then an LLM
  writes a report that a rule-based check and a separate judge model verify claim by claim. Every report is logged.
- **Production practices.** DVC pipeline, MLflow tracking and registry, two FastAPI services, a Streamlit dashboard,
  drift monitoring, and CI on every pull request.

## Architecture
```mermaid
flowchart LR
  CT[(ClinicalTrials.gov)] --> PIPE[DVC pipeline<br/>ingest → validate → clean → features]
  PIPE --> TRAIN[baseline + LightGBM<br/>MLflow tracking]
  TRAIN --> GATE{registry gate<br/>@champion}
  GATE --> RISK[Risk API :8000<br/>FastAPI]
  CT --> DOCS[(79k trial documents<br/>+ embeddings)]
  DOCS --> AGENT[Agent service :8001<br/>hybrid search + LangGraph + LLM judge]
  AGENT -- HTTP --> RISK
  UI[Streamlit dashboard] --> RISK
  UI --> AGENT
  PIPE --> DRIFT[drift: PSI] --> GATE
```
The risk API and the agent service are separate processes: LightGBM and PyTorch can't share one process on macOS
(OpenMP), and the split also isolates failures and lets the slow report path scale on its own.
Details: [docs/design/as-built.md](docs/design/as-built.md).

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

## Tests and CI
`pytest` runs 78 tests: leakage rules, input contracts, train-serve parity, the registry gate, retrieval and its
leakage filter, the agent's retry loop and tools (with fake LLMs), the services, the dashboard (Streamlit AppTest)
and drift detection. CI runs lint, a format check and the tests on every pull request, and `main` only accepts green
pull requests. Data and models are not in git, so 25 tests that need them skip in CI and run locally after
`dvc repro`.

## Project structure
```
src/ingestion   download trials        src/training    baseline, LightGBM, registry gate
src/validation  pandera checks         src/evaluation  metrics, SHAP, calibration
src/processing  cleaning, labels       src/serving     risk API (FastAPI)
src/features    leakage-safe features  src/agent       retrieval, report graph, judge, agent service
src/monitoring  drift (PSI), retrain   app/            Streamlit dashboard
docs/           design, ADRs, model card, runbooks
```

## Limitations
- Trial records can be edited after the start, and the registry keeps no start-day snapshots, so some leakage may
  remain ([ADR-0005](docs/adr/0005-residual-leakage-no-snapshots.md)).
- Reports take 1–3 minutes on the free LLM tier; in the cloud they run as queued jobs (two at a time, 20 per day on the demo).
- Everything runs on one machine. Cloud deployment is the next phase ([planned design](docs/design/HLD.md)).

## Roadmap
1. Run the full 20-trial agent evaluation for both report modes (fixed workflow and tool-using agent).
2. Deploy: containers, a DVC remote so CI can test the models too, scheduled drift checks with alerts.
3. Reports as background jobs instead of 30–110 second requests.

## Data and disclaimer
Data comes from the public [ClinicalTrials.gov API](https://clinicaltrials.gov/data-api/api). This project is not
affiliated with ClinicalTrials.gov or any company, and its output is not medical or regulatory advice.
