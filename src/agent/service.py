"""Agent service: cited risk reports, on its own port (8001) locally and as the worker on AWS.

It runs apart from the risk API (port 8000): the agent needs PyTorch, the risk API needs LightGBM,
and the two can't share one process (OpenMP). The agent calls the risk API over HTTP.

    uvicorn src.agent.service:app --port 8001

Locally, POST /report answers synchronously. On AWS, the risk API queues jobs in SQS, and the Lambda
Web Adapter delivers each SQS message to POST /events here (the worker).
"""

import json
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path as FilePath

import httpx
import pandas as pd
import yaml
from fastapi import FastAPI, HTTPException, Path, Request

from src.agent.agent_graph import make_pipeline
from src.agent.graph import state_for_trial
from src.serving import jobs
from src.serving.artifacts import download_prefix
from src.serving.schemas import NewTrial
from src.serving.secrets import auth_headers, load_ssm_secrets


def use_cloud_data(params: dict) -> None:
    """AGENT_DATA_S3_URI set (AWS): download documents, embeddings and trials to /tmp and use those."""
    uri = os.getenv("AGENT_DATA_S3_URI")
    if not uri:
        return
    import boto3  # only on AWS

    folder = download_prefix(uri, FilePath("/tmp/agent-data"), boto3.client("s3"))
    for section, key in [
        ("retrieval", "documents_path"),
        ("retrieval", "vectors_path"),
        ("documents", "clean_path"),
    ]:
        params[section][key] = str(folder / FilePath(params[section][key]).name)


def load_resources(app: FastAPI) -> None:
    """Documents, search indexes and models: loaded once, kept in app.state."""
    timings, start = {}, time.perf_counter()

    def lap(
        part: str,
    ) -> None:  # seconds since the previous lap, to see what makes startup slow
        nonlocal start
        timings[part] = round(time.perf_counter() - start, 2)
        start = time.perf_counter()

    load_ssm_secrets()  # on AWS: GOOGLE_API_KEY and API_TOKEN from SSM
    lap("secrets")
    with open("params.yaml") as f:
        params = yaml.safe_load(f)
    # In a container or on AWS, the risk API and a writable audit path differ from the laptop
    agent_cfg = params["agent"]
    agent_cfg["api_url"] = os.getenv("RISK_API_URL", agent_cfg["api_url"])
    agent_cfg["audit_path"] = os.getenv("AUDIT_PATH", agent_cfg["audit_path"])
    use_cloud_data(params)
    lap("data_download")
    docs = pd.read_parquet(params["retrieval"]["documents_path"])
    clean = pd.read_parquet(params["documents"]["clean_path"])
    lap("data_read")
    app.state.params, app.state.docs, app.state.clean = params, docs, clean
    app.state.known_ids = set(docs["nct_id"]) & set(clean["nct_id"])
    app.state.pipeline = make_pipeline(params, docs)
    lap("pipeline")
    timings |= (
        app.state.pipeline.startup_timings
    )  # the pipeline's own parts (indexes, models)
    app.state.startup_timings = timings
    print(
        json.dumps({"startup_timings": timings}), flush=True
    )  # one log line, easy to find
    app.state.jobs, _ = jobs.from_env()
    # must match the queue's maxReceiveCount, so the last try is known
    app.state.max_receives = int(os.getenv("MAX_RECEIVES", "3"))
    if os.getenv(
        "AUDIT_S3_URI"
    ):  # on AWS: one audit object per report in S3 (/tmp is temporary)
        import boto3

        app.state.pipeline.write_audit = jobs.S3AuditWriter(
            boto3.client("s3"), os.environ["AUDIT_S3_URI"]
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load everything once at startup, not on every request."""
    load_resources(app)  # a normal function: file reads don't belong inside async code
    yield


app = FastAPI(title="TrialSentinel Agent Service", version="0.2.0", lifespan=lifespan)


def search_text(new: NewTrial) -> str:
    """What the evidence search looks for: the conditions FIRST, then the title and description.

    Measured on a generic description with the condition "Leukemias": with the conditions at the
    end, 2 of the final 8 trials were leukemia trials (the reranker weighs the start of the text
    most); with the conditions first, 6 of 8.
    """
    return (
        f"Conditions: {', '.join(new.trial.conditions)}\n{new.title}\n{new.description}"
    )


def new_trial_state(new: NewTrial) -> dict:
    """The pipeline's starting state for a new trial (no ID yet, so nothing to exclude)."""
    return {
        "nct_id": None,
        "trial": new.trial.model_dump(),
        "text": search_text(new),
        "start_date": pd.Timestamp(new.start_date),
    }


def report_payload(out: dict, mode: str, seconds: float) -> dict:
    """The report as the API returns it (the same shape for the sync and the async flow)."""
    faith = out.get("faithfulness") or {}
    return {
        "request_id": out["request_id"],  # the same ID as the audit record
        "nct_id": out["nct_id"],
        "mode": mode,
        "report": out["report"],
        "citation_check": out["check"],
        "faithfulness": {
            "score": faith.get("score"),
            "judged_by": faith.get("judged_by"),
            "error": faith.get("error"),
            "not_supported": [
                c for c in faith.get("claims", []) if c["verdict"] != "SUPPORTED"
            ],
        },
        "attempts": out["attempts"],
        "written_by": out["written_by"],
        "sources": list(out["trials"]["nct_id"]),
        "tool_calls": out.get("tool_calls"),
        "timings": out.get("timings"),
        "seconds": round(seconds, 1),
    }


def run_report(request: Request, state: dict) -> dict:
    """Run the pipeline (workflow or agent) and turn known failures into clear HTTP errors."""
    start = time.time()
    try:
        out = request.app.state.pipeline.graph.invoke(state)
    except httpx.HTTPError as error:  # connection refused, timeout
        raise HTTPException(
            503, "risk API unreachable: start it on port 8000"
        ) from error
    except Exception as error:
        if "RESOURCE_EXHAUSTED" in str(error):  # Gemini's 429 quota error
            raise HTTPException(503, "LLM quota exhausted: try again later") from error
        raise  # anything else is a real bug: let it show as a 500
    return report_payload(
        out, request.app.state.params["agent"]["mode"], time.time() - start
    )


def process_job(request: Request, job_id: str, receives: int) -> None:
    """Run one queued job. SQS delivers at least once, so a finished job is skipped (idempotent)."""
    store = request.app.state.jobs
    job = store.get(job_id)
    if job is None or job["status"] == "done":
        return
    store.update(job_id, status="running", attempts=receives)
    new = NewTrial.model_validate(json.loads(job["request_json"]))
    try:
        result = run_report(request, new_trial_state(new))
    except Exception as error:
        final = (
            receives >= request.app.state.max_receives
        )  # last try: tell the user it failed
        detail = getattr(error, "detail", None) or str(error)
        store.update(
            job_id, status="failed" if final else "retrying", error=str(detail)[:500]
        )
        raise  # a failed response makes SQS retry, and after the last try move it to the dead-letter queue
    store.update(job_id, status="done", result_json=json.dumps(result))


@app.get("/health")
def health(request: Request) -> dict:
    """Is the service up, which mode does it run, and can it reach the risk API?"""
    agent_cfg = request.app.state.params["agent"]
    try:
        reachable = (
            httpx.get(
                f"{agent_cfg['api_url']}/health", timeout=3, headers=auth_headers()
            ).status_code
            == 200
        )
    except httpx.HTTPError:
        reachable = False
    return {
        "status": "ok",
        "mode": agent_cfg["mode"],
        "risk_api": "reachable" if reachable else "unreachable",
        "startup_timings": getattr(request.app.state, "startup_timings", None),
    }


@app.get("/report/{nct_id}")
def report_existing(
    request: Request, nct_id: str = Path(pattern=r"^NCT\d{8}$")
) -> dict:
    """Report for an existing trial, as if it were new on its start day (demos, evaluation)."""
    if nct_id not in request.app.state.known_ids:
        raise HTTPException(404, f"{nct_id} is not in the dataset")
    s = request.app.state
    return run_report(request, state_for_trial(nct_id, s.docs, s.clean))


@app.post("/report")
def report_new(new: NewTrial, request: Request) -> dict:
    """Report for a new trial, synchronously (local development)."""
    return run_report(request, new_trial_state(new))


@app.post("/events")
def sqs_events(event: dict, request: Request) -> dict:
    """SQS messages forwarded by the Lambda Web Adapter (the queue sends one message at a time)."""
    if getattr(request.app.state, "jobs", None) is None:
        raise HTTPException(503, "no job table configured (REPORT_TABLE)")
    records = event.get("Records", [])
    for record in records:
        receives = int(record.get("attributes", {}).get("ApproximateReceiveCount", "1"))
        process_job(request, json.loads(record["body"])["job_id"], receives)
    return {"processed": len(records)}
