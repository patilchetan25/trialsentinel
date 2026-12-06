"""The dashboard, run by Streamlit's AppTest (no browser) against fake API answers (no services)."""

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from app import api_client

APP = "../app/streamlit_app.py"  # AppTest resolves paths from this test file
OPTIONS = {
    "phase": ["PHASE2", "PHASE3"],
    "sponsor_class": ["INDUSTRY", "OTHER"],
    "allocation": ["RANDOMIZED"],
    "masking": ["NONE", "DOUBLE"],
    "primary_purpose": ["TREATMENT"],
    "sex": ["ALL"],
    "intervention_types": ["DRUG", "DEVICE"],
}
ANSWERS = {
    "/health": {"status": "ok", "mode": "workflow"},
    "/options": OPTIONS,
    "/predict": {
        "risk_score": 0.2,
        "predicted_months": 30,
        "months_range": {"low": 20, "high": 40},
    },
    "/explain": {
        "top_features": [{"feature": "phase", "value": "PHASE2", "shap": 0.1}]
    },
    "/report": {
        "request_id": "abc-123",
        "report": "## Summary\nRisk is 20.0% [MODEL].",
        "citation_check": {"passed": True},
        "faithfulness": {"score": 1.0, "error": None, "not_supported": []},
        "attempts": 1,
        "written_by": "fake-llm",
        "sources": ["NCT00000001"],
    },
}


class FakeResponse:
    def __init__(self, status_code, body):
        self.status_code, self.body, self.text = status_code, body, str(body)

    def json(self):
        return self.body


def fake_services(monkeypatch, down=False):
    """Replace every HTTP call with a canned answer by path (or a refused connection)."""
    sent = []

    def request(method, url, timeout, **kwargs):
        if down:
            raise httpx.ConnectError("refused")
        path = "/" + url.split("/", 3)[3]
        sent.append((method, path, kwargs.get("json")))
        if path == "/reports":  # async: queued at once
            return FakeResponse(202, {"job_id": "job-1", "status": "queued"})
        if path.startswith("/reports/"):  # async: the job is already done
            return FakeResponse(200, {"status": "done", "result": ANSWERS["/report"]})
        return FakeResponse(200, ANSWERS[path])

    monkeypatch.setattr(httpx, "request", request)
    return sent


def test_a_down_api_shows_a_message_not_a_crash(monkeypatch):
    fake_services(monkeypatch, down=True)
    at = AppTest.from_file(APP).run()
    assert not at.exception
    assert "Risk API not reachable" in at.error[0].value
    assert "🔴 Risk API" in [m.value for m in at.sidebar.markdown]


def fill_report_form(at):
    """The report fields start empty: the user describes the trial they assessed."""
    next(t for t in at.text_input if t.label == "Title").set_value(
        "Drug X in breast cancer"
    )
    next(t for t in at.text_area if t.label == "Description").set_value(
        "A randomized phase 2 study of drug X in adults with breast cancer."
    )


def test_an_empty_description_is_caught_before_sending(monkeypatch):
    sent = fake_services(monkeypatch)
    at = AppTest.from_file(APP).run()
    at.button[0].click().run()  # "Assess risk"
    at.button[1].click().run()  # "Write evidence report" with the fields left empty
    assert "Please describe the trial" in at.warning[0].value
    assert not any(path in ("/report", "/reports") for _, path, _ in sent)


def test_assessing_a_new_trial_drops_the_old_job_link(monkeypatch):
    monkeypatch.setenv("REPORTS_ASYNC", "1")
    fake_services(monkeypatch)
    at = AppTest.from_file(APP).run()
    at.button[0].click().run()  # first trial
    fill_report_form(at)
    at.button[1].click().run()  # its report: the job ID goes into the page link
    assert at.query_params["job"] == "job-1"
    at.button[0].click().run()  # the user assesses another trial
    assert "job" not in at.query_params  # so the old report can't come back
    assert not any("Risk is 20.0% [MODEL]" in m.value for m in at.markdown)


def test_dropdowns_come_from_the_api(monkeypatch):
    fake_services(monkeypatch)
    at = AppTest.from_file(APP).run()
    assert not at.exception
    phase = next(s for s in at.selectbox if s.label == "Phase")
    assert phase.options == OPTIONS["phase"]  # nothing typed into the UI code


def test_assess_then_report_end_to_end(monkeypatch):
    sent = fake_services(monkeypatch)
    at = AppTest.from_file(APP).run()
    at.button[0].click().run()  # "Assess risk"
    assert at.metric[0].value == "20.0%"
    predict_body = next(body for method, path, body in sent if path == "/predict")
    assert (
        predict_body["conditions"] == ["Type 2 Diabetes"]
        and predict_body["max_age_years"] == 75
    )
    fill_report_form(at)
    at.button[1].click().run()  # "Write evidence report"
    assert not at.exception
    report_body = next(body for method, path, body in sent if path == "/report")
    assert report_body["trial"] == predict_body  # the report uses the assessed trial
    assert any("Risk is 20.0% [MODEL]" in m.value for m in at.markdown)
    assert any("clinicaltrials.gov/study/NCT00000001" in m.value for m in at.markdown)


def test_validation_errors_become_readable_messages(monkeypatch):
    detail = [
        {
            "loc": ["body", "description"],
            "msg": "String should have at least 20 characters",
        }
    ]

    def request(method, url, timeout, **kwargs):
        return FakeResponse(422, {"detail": detail})

    monkeypatch.setattr(httpx, "request", request)
    with pytest.raises(
        api_client.ServiceError, match="422: description: String should have"
    ):
        api_client.report({})


def test_deployed_dashboard_queues_the_report_and_polls(monkeypatch):
    monkeypatch.setenv("REPORTS_ASYNC", "1")
    sent = fake_services(monkeypatch)
    at = AppTest.from_file(APP).run()
    at.button[0].click().run()  # "Assess risk"
    fill_report_form(at)
    at.button[1].click().run()  # "Write evidence report"
    assert not at.exception
    paths = [path for _, path, _ in sent]
    assert "/reports" in paths and "/reports/job-1" in paths and "/report" not in paths
    assert any("Risk is 20.0% [MODEL]" in m.value for m in at.markdown)


def test_a_job_link_reopens_the_report_without_the_form(monkeypatch):
    monkeypatch.setenv("REPORTS_ASYNC", "1")
    sent = fake_services(monkeypatch)
    at = AppTest.from_file(APP)
    at.query_params["job"] = "job-1"  # the user opens a bookmarked link
    at.run()
    assert not at.exception
    assert ("GET", "/reports/job-1", None) in sent and not any(
        p == "/predict" for _, p, _ in sent
    )
    assert any("Risk is 20.0% [MODEL]" in m.value for m in at.markdown)
    assert not at.button  # no form: just the report


def test_waiting_too_long_keeps_the_job_instead_of_failing(monkeypatch):
    def request(method, url, timeout, **kwargs):
        return FakeResponse(200, {"status": "queued"})

    monkeypatch.setattr(httpx, "request", request)
    with pytest.raises(api_client.ServiceError, match="still queued after 10 minutes"):
        api_client.wait_for_report("job-1", poll_seconds=0, timeout=0)


def test_streamlit_cloud_secrets_set_the_api_address_and_token(monkeypatch):
    for key in ("RISK_API_URL", "API_TOKEN", "REPORTS_ASYNC"):
        monkeypatch.setenv(
            key, "unset"
        )  # registered, so the test restores the environment afterwards
    seen = []

    def request(method, url, timeout, headers=None, **kwargs):
        seen.append((url.split("/", 3)[2], (headers or {}).get("x-api-token")))
        return FakeResponse(200, ANSWERS["/" + url.split("/", 3)[3]])

    monkeypatch.setattr(httpx, "request", request)
    at = AppTest.from_file(APP)
    at.secrets["RISK_API_URL"] = (
        "https://cloud-api.example"  # what Streamlit Cloud provides
    )
    at.secrets["API_TOKEN"] = "cloud-token"
    at.secrets["REPORTS_ASYNC"] = (
        "1"  # deployed: reports go through the API, no agent service address
    )
    at.run()
    assert not at.exception
    assert seen and all(
        host == "cloud-api.example" for host, _ in seen
    )  # not 127.0.0.1
    assert all(token == "cloud-token" for _, token in seen)
