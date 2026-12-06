"""Secrets from SSM and the API token check (fake SSM client, no AWS)."""

import pytest
from fastapi.testclient import TestClient

from src.serving.app import app
from src.serving.secrets import auth_headers, load_ssm_secrets
from tests.test_jobs import FakeQueue, FakeStore
from tests.test_service import NEW


class FakeSSM:
    def __init__(self):
        self.asked = []

    def get_parameter(self, Name, WithDecryption):
        self.asked.append((Name, WithDecryption))
        return {"Parameter": {"Value": f"value-of-{Name}"}}


def test_secrets_are_loaded_only_when_missing(monkeypatch):
    monkeypatch.setenv(
        "SSM_SECRETS", "API_TOKEN=/ts/api_token, GOOGLE_API_KEY=/ts/google"
    )
    monkeypatch.delenv("API_TOKEN", raising=False)
    monkeypatch.setenv("GOOGLE_API_KEY", "already-set")  # e.g. from .env locally
    ssm = FakeSSM()
    assert load_ssm_secrets(ssm) == ["API_TOKEN"]
    assert ssm.asked == [("/ts/api_token", True)]  # decrypted, and only the missing one
    import os

    assert os.environ["API_TOKEN"] == "value-of-/ts/api_token"


def test_nothing_to_load_locally(monkeypatch):
    monkeypatch.delenv("SSM_SECRETS", raising=False)
    assert load_ssm_secrets(ssm=None) == []  # no SSM client is even created


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("API_TOKEN", "secret")
    app.state.jobs, app.state.queue = FakeStore(), FakeQueue()
    yield TestClient(app)
    app.state.jobs = app.state.queue = None


def test_token_is_required_except_for_health(client):
    assert client.post("/reports", json=NEW).status_code == 401
    wrong = {"x-api-token": "guess"}
    assert client.post("/reports", json=NEW, headers=wrong).status_code == 401
    right = {"x-api-token": "secret"}
    assert client.post("/reports", json=NEW, headers=right).status_code == 202
    assert client.get("/openapi.json").status_code == 200  # open paths need no token


def test_auth_headers(monkeypatch):
    monkeypatch.delenv("API_TOKEN", raising=False)
    assert auth_headers() == {}
    monkeypatch.setenv("API_TOKEN", "t")
    assert auth_headers() == {"x-api-token": "t"}
