"""Agent service: cited risk reports over HTTP, on its own port (8001).

It runs apart from the risk API (port 8000): the agent needs PyTorch, the risk API needs LightGBM,
and the two can't share one process (OpenMP). The agent calls the risk API over HTTP.

    uvicorn src.agent.service:app --port 8001
"""

import os
import time
from contextlib import asynccontextmanager
from datetime import date

import httpx
import pandas as pd
import yaml
from fastapi import FastAPI, HTTPException, Path, Request
from pydantic import BaseModel, ConfigDict, Field

from src.agent.agent_graph import make_pipeline
from src.agent.graph import state_for_trial
from src.serving.schemas import TrialInput


class NewTrial(BaseModel):
    """A new trial: start-day features (same contract as /predict), its text and its start date."""

    model_config = ConfigDict(extra="forbid")

    trial: TrialInput
    title: str = Field(min_length=5)
    description: str = Field(min_length=20)  # used to search for similar earlier trials
    start_date: date  # only trials that started before this date are used as evidence


def load_resources(app: FastAPI) -> None:
    """Documents, search indexes and models: loaded once, kept in app.state."""
    with open("params.yaml") as f:
        params = yaml.safe_load(f)
    # In a container or on AWS, the risk API and a writable audit path differ from the laptop
    agent_cfg = params["agent"]
    agent_cfg["api_url"] = os.getenv("RISK_API_URL", agent_cfg["api_url"])
    agent_cfg["audit_path"] = os.getenv("AUDIT_PATH", agent_cfg["audit_path"])
    docs = pd.read_parquet(params["retrieval"]["documents_path"])
    clean = pd.read_parquet(params["documents"]["clean_path"])
    app.state.params, app.state.docs, app.state.clean = params, docs, clean
    app.state.known_ids = set(docs["nct_id"]) & set(clean["nct_id"])
    app.state.pipeline = make_pipeline(params, docs)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load everything once at startup, not on every request."""
    load_resources(app)  # a normal function: file reads don't belong inside async code
    yield


app = FastAPI(title="TrialSentinel Agent Service", version="0.1.0", lifespan=lifespan)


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
    faith = out.get("faithfulness") or {}
    return {
        "request_id": out["request_id"],  # the same ID as the line in the audit log
        "nct_id": out["nct_id"],
        "mode": request.app.state.params["agent"]["mode"],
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
        "seconds": round(time.time() - start, 1),
    }


@app.get("/health")
def health(request: Request) -> dict:
    """Is the service up, which mode does it run, and can it reach the risk API?"""
    agent_cfg = request.app.state.params["agent"]
    try:
        reachable = (
            httpx.get(f"{agent_cfg['api_url']}/health", timeout=3).status_code == 200
        )
    except httpx.HTTPError:
        reachable = False
    return {
        "status": "ok",
        "mode": agent_cfg["mode"],
        "risk_api": "reachable" if reachable else "unreachable",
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
    """Report for a new trial: risk model + similar earlier trials + cited report."""
    state = {
        "nct_id": None,  # a new trial has no ID yet: nothing to exclude
        "trial": new.trial.model_dump(),
        "text": f"{new.title}\n{new.description}",  # same shape as the documents: title, then summary
        "start_date": pd.Timestamp(new.start_date),
    }
    return run_report(request, state)
