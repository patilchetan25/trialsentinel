"""HTTP calls from the dashboard to the two services. The dashboard has no model of its own.

The addresses come from environment variables, so a deployed dashboard can point at hosted services.
"""

import os
import time

import httpx

SETTINGS = ("RISK_API_URL", "AGENT_API_URL", "API_TOKEN", "REPORTS_ASYNC")


def use_settings(settings) -> None:
    """Copy the app's settings (on Streamlit Cloud: its secrets) into the environment, read below."""
    for key in SETTINGS:
        if key in settings:
            os.environ[key] = str(settings[key])


def risk_api() -> str:
    """Read at every call, not once at import, so settings applied at startup are always seen."""
    return os.getenv("RISK_API_URL", "http://127.0.0.1:8000")


def agent_api() -> str:
    return os.getenv("AGENT_API_URL", "http://127.0.0.1:8001")


class ServiceError(Exception):
    """A service is down or refused the request; the message is safe to show to users."""


def call(method: str, url: str, timeout: float, **kwargs) -> dict:
    """One request; connection problems and 4xx/5xx answers become a readable ServiceError."""
    try:
        token = os.getenv(
            "API_TOKEN"
        )  # deployed: a Streamlit secret; locally not needed
        headers = {"x-api-token": token} if token else {}
        response = httpx.request(
            method, url, timeout=timeout, headers=headers, **kwargs
        )
    except httpx.HTTPError as error:
        raise ServiceError(f"can't reach {url.split('/')[2]}") from error
    if response.status_code >= 400:
        detail = response.json().get("detail", response.text)
        if isinstance(detail, list):  # 422: one entry per invalid field
            detail = "; ".join(
                f"{'.'.join(map(str, d['loc'][1:]))}: {d['msg']}" for d in detail
            )
        raise ServiceError(f"{response.status_code}: {detail}")
    return response.json()


def health(base_url: str) -> dict | None:
    """The service's /health answer, or None if it can't be reached."""
    try:
        return call("GET", f"{base_url}/health", timeout=3)
    except ServiceError:
        return None


def options() -> dict:
    """Allowed values for every dropdown, straight from the risk API."""
    return call("GET", f"{risk_api()}/options", timeout=5)


def assess(trial: dict) -> dict:
    """Risk, duration and the top factors for one trial."""
    predict = call("POST", f"{risk_api()}/predict", timeout=10, json=trial)
    explain = call(
        "POST", f"{risk_api()}/explain", timeout=10, json=trial, params={"top_k": 5}
    )
    return {"predict": predict, "explain": explain}


def report(new_trial: dict) -> dict:
    """A cited evidence report from the agent service (slow: it searches and calls an LLM)."""
    return call("POST", f"{agent_api()}/report", timeout=180, json=new_trial)


def reports_are_async() -> bool:
    """On AWS (REPORTS_ASYNC=1) reports are queued jobs; locally the agent service answers directly."""
    return os.getenv("REPORTS_ASYNC") == "1"


STATUS_TEXT = {  # what each job status means, in words for the user
    "queued": "In line: waiting for a free report worker",
    "running": "Writing the report: searching earlier trials, then the AI writes and checks it",
    "retrying": "A step failed; trying again automatically",
}


def submit_report(new_trial: dict) -> str:
    """Queue a report job on the API; returns its job ID at once."""
    return call("POST", f"{risk_api()}/reports", timeout=10, json=new_trial)["job_id"]


def wait_for_report(
    job_id: str, on_update=None, poll_seconds: float = 3, timeout: float = 600
) -> dict:
    """Ask for the job's status every few seconds until it is done or failed (or the time is up)."""
    deadline = time.monotonic() + timeout
    while True:
        status = call("GET", f"{risk_api()}/reports/{job_id}", timeout=10)
        if on_update:
            on_update(status["status"])
        if status["status"] == "done":
            return status["result"]
        if status["status"] == "failed":
            raise ServiceError(f"report failed: {status.get('error', 'unknown error')}")
        if time.monotonic() >= deadline:  # not an error: the job keeps running
            raise ServiceError(
                f"the report is still {status['status']} after 10 minutes"
            )
        time.sleep(poll_seconds)
