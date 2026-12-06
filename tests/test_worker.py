"""The worker: SQS messages (via the Lambda Web Adapter's /events) run report jobs; retries and idempotency."""

import json

import pytest
from fastapi.testclient import TestClient

from src.agent.service import app
from src.serving import jobs
from tests.test_jobs import FakeStore
from tests.test_service import NEW, FakeGraph


def sqs_event(job_id, receives=1):
    """The shape of an SQS event as Lambda delivers it."""
    body = json.dumps({"job_id": job_id})
    return {
        "Records": [
            {"body": body, "attributes": {"ApproximateReceiveCount": str(receives)}}
        ]
    }


@pytest.fixture
def worker():
    store = FakeStore()
    job = jobs.new_job(NEW)
    store.put(job)
    app.state.params = {"agent": {"mode": "workflow", "api_url": "http://risk-api"}}
    app.state.jobs, app.state.max_receives = store, 3
    app.state.pipeline = type("P", (), {"graph": FakeGraph()})()
    return TestClient(app, raise_server_exceptions=False), store, job["job_id"]


def test_a_queued_job_runs_and_stores_its_result(worker):
    client, store, job_id = worker
    assert client.post("/events", json=sqs_event(job_id)).status_code == 200
    job = store.get(job_id)
    assert (
        job["status"] == "done"
        and json.loads(job["result_json"])["request_id"] == "abc-123"
    )
    state = app.state.pipeline.graph.states[0]
    assert state["nct_id"] is None
    assert state["text"].startswith("Conditions: Breast Cancer\n" + NEW["title"])


def test_a_duplicate_delivery_is_skipped(worker):
    client, _, job_id = worker
    client.post("/events", json=sqs_event(job_id))
    client.post("/events", json=sqs_event(job_id))  # SQS delivers at least once
    assert len(app.state.pipeline.graph.states) == 1  # the report was written only once


def test_a_failure_is_retried_and_failed_on_the_last_try(worker):
    client, store, job_id = worker
    app.state.pipeline.graph.error = RuntimeError("Gemini timeout")
    assert (
        client.post("/events", json=sqs_event(job_id, receives=1)).status_code == 500
    )  # SQS retries
    assert store.get(job_id)["status"] == "retrying"
    assert (
        client.post("/events", json=sqs_event(job_id, receives=3)).status_code == 500
    )  # to the DLQ
    job = store.get(job_id)
    assert job["status"] == "failed" and "Gemini timeout" in job["error"]
