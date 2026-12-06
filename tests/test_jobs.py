"""Async report jobs on the risk API: submit (202), status, and failure cases, with a fake table and queue."""

import json

import pytest
from fastapi.testclient import TestClient

from src.serving import jobs
from src.serving.app import app
from tests.test_artifacts import FakeS3
from tests.test_service import NEW


class FakeStore:
    def __init__(self):
        self.items = {}

    def put(self, job):
        self.items[job["job_id"]] = dict(job)

    def get(self, job_id):
        return self.items.get(job_id)

    def update(self, job_id, **fields):
        self.items[job_id].update(fields)

    def count_today(self, day, cap, expires_at):
        counter = self.items.setdefault(f"counter#{day}", {"count": 0})
        if counter["count"] >= cap:
            return False
        counter["count"] += 1
        return True


class FakeQueue:
    def __init__(self, fail=False):
        self.sent, self.fail = [], fail

    def send(self, job_id):
        if self.fail:
            raise RuntimeError("SQS down")
        self.sent.append(job_id)


@pytest.fixture
def client():
    # no "with": the lifespan (model loading) is skipped; the report endpoints don't need the model
    app.state.jobs, app.state.queue = FakeStore(), FakeQueue()
    yield TestClient(app)
    app.state.jobs = app.state.queue = None


def test_submit_queues_a_saved_job_and_returns_202(client):
    response = client.post("/reports", json=NEW)
    assert response.status_code == 202
    job_id = response.json()["job_id"]
    assert app.state.queue.sent == [job_id]
    stored = app.state.jobs.get(job_id)
    assert (
        stored["status"] == "queued"
        and json.loads(stored["request_json"])["title"] == NEW["title"]
    )


def test_status_shows_the_result_when_done(client):
    job_id = client.post("/reports", json=NEW).json()["job_id"]
    assert client.get(f"/reports/{job_id}").json()["status"] == "queued"
    app.state.jobs.update(
        job_id, status="done", result_json=json.dumps({"report": "ok"}), attempts=1
    )
    body = client.get(f"/reports/{job_id}").json()
    assert body["status"] == "done" and body["result"] == {"report": "ok"}
    assert "request_json" not in body  # the stored request is never returned


def test_unknown_and_malformed_job_ids(client):
    assert (
        client.get("/reports/00000000-0000-0000-0000-000000000000").status_code == 404
    )
    assert client.get("/reports/not-a-uuid").status_code == 422


def test_invalid_trial_is_rejected_before_anything_is_queued(client):
    bad = NEW | {"trial": NEW["trial"] | {"phase": "PHASE9"}}
    assert client.post("/reports", json=bad).status_code == 422
    assert app.state.queue.sent == []


def test_queue_failure_marks_the_job_failed(client):
    app.state.queue = FakeQueue(fail=True)
    response = client.post("/reports", json=NEW)
    assert response.status_code == 503
    (job,) = app.state.jobs.items.values()
    assert job["status"] == "failed"  # not stuck in "queued" forever


def test_not_configured_locally_gives_a_clear_503():
    app.state.jobs = app.state.queue = None
    assert (
        "not configured" in TestClient(app).post("/reports", json=NEW).json()["detail"]
    )


def test_audit_records_go_to_dated_s3_keys():
    s3 = FakeS3()
    jobs.S3AuditWriter(s3, "s3://bkt/audit/reports/")(
        {"request_id": "abc", "timestamp": "2026-12-06T10:00:00+00:00", "report": "r"}
    )
    assert list(s3.objects) == [("bkt", "audit/reports/2026/12/06/abc.json")]


def test_daily_cap_returns_429_and_queues_nothing_more(client, monkeypatch):
    monkeypatch.setenv("DAILY_REPORT_CAP", "2")
    assert [client.post("/reports", json=NEW).status_code for _ in range(3)] == [
        202,
        202,
        429,
    ]
    assert len(app.state.queue.sent) == 2  # the third request never reached the queue
    assert "daily demo limit" in client.post("/reports", json=NEW).json()["detail"]


def test_counter_rows_are_not_readable_as_jobs(client):
    # counters share the table, but their keys ("counter#...") can never pass the job ID check
    assert client.get("/reports/counter%232026-12-06").status_code == 422
