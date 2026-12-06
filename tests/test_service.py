"""Agent service endpoints, tested with a fake pipeline (no models, no LLM, no network)."""

import httpx
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.agent import service
from src.agent.service import app

TRIAL = {
    "phase": "phase2",
    "sponsor_class": "OTHER",
    "allocation": "RANDOMIZED",
    "masking": "NONE",
    "primary_purpose": "TREATMENT",
    "sex": "ALL",
    "intervention_types": ["DRUG"],
    "conditions": ["Breast Cancer"],
    "min_age_years": 18,
    "healthy_volunteers": False,
}
NEW = {
    "trial": TRIAL,
    "title": "Drug X in breast cancer",
    "description": "A randomized phase 2 study of drug X in adults with breast cancer.",
    "start_date": "2017-06-01",
}
OUT = {
    "request_id": "abc-123",
    "nct_id": None,
    "report": "## Summary\n...",
    "check": {"passed": True, "problems": [], "cited_ids": ["NCT00000001"]},
    "faithfulness": {
        "score": 0.5,
        "judged_by": "judge",
        "claims": [
            {"claim": "a", "ids": ["MODEL"], "verdict": "SUPPORTED"},
            {"claim": "b", "ids": ["MODEL"], "verdict": "NOT_SUPPORTED"},
        ],
    },
    "attempts": 1,
    "written_by": "writer",
    "trials": pd.DataFrame({"nct_id": ["NCT00000001"]}),
}


class FakeGraph:
    """Returns OUT, or raises the given error; remembers the state it was sent."""

    def __init__(self, error=None):
        self.error, self.states = error, []

    def invoke(self, state):
        self.states.append(state)
        if self.error:
            raise self.error
        return OUT


@pytest.fixture
def client():
    # TestClient without "with" skips the lifespan, so no data or models load; we set the state
    app.state.params = {"agent": {"mode": "workflow", "api_url": "http://risk-api"}}
    app.state.known_ids = {"NCT00000001"}
    app.state.docs = app.state.clean = None
    app.state.pipeline = type("P", (), {"graph": FakeGraph()})()
    return TestClient(app)


def test_new_trial_report_builds_a_leakage_safe_state(client):
    response = client.post("/report", json=NEW)
    assert response.status_code == 200
    body = response.json()
    assert body["request_id"] == "abc-123" and body["sources"] == ["NCT00000001"]
    assert body["faithfulness"]["not_supported"] == [OUT["faithfulness"]["claims"][1]]
    state = app.state.pipeline.graph.states[0]
    assert state["nct_id"] is None and state["start_date"] == pd.Timestamp("2017-06-01")
    # the conditions come first (the reranker weighs the start most), then title and description
    assert state["text"].startswith(
        "Conditions: Breast Cancer\nDrug X in breast cancer\n"
    )
    assert state["trial"]["phase"] == "PHASE2"  # normalized by the shared contract


def test_new_trial_uses_the_same_strict_contract(client):
    bad_phase = NEW | {"trial": TRIAL | {"phase": "PHASE9"}}
    leaky = NEW | {"trial": TRIAL | {"why_stopped": "low accrual"}}
    assert client.post("/report", json=bad_phase).status_code == 422
    assert client.post("/report", json=leaky).status_code == 422  # unknown field
    assert (
        client.post("/report", json=NEW | {"description": "short"}).status_code == 422
    )


def test_existing_trial_ids_are_checked(client):
    assert client.get("/report/NCT99999999").status_code == 404  # well-formed, unknown
    assert client.get("/report/not-an-id").status_code == 422  # wrong format


def test_risk_api_down_and_llm_quota_become_clear_503s(client):
    app.state.pipeline.graph.error = httpx.ConnectError("refused")
    response = client.post("/report", json=NEW)
    assert (
        response.status_code == 503
        and "risk API unreachable" in response.json()["detail"]
    )
    app.state.pipeline.graph.error = RuntimeError("429 RESOURCE_EXHAUSTED: quota")
    response = client.post("/report", json=NEW)
    assert response.status_code == 503 and "quota" in response.json()["detail"]


def test_health_reports_an_unreachable_risk_api(client, monkeypatch):
    def refuse(*args, **kwargs):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(service.httpx, "get", refuse)
    assert client.get("/health").json() == {
        "status": "ok",
        "mode": "workflow",
        "risk_api": "unreachable",
        "startup_timings": None,  # only set once the real startup has run
    }
