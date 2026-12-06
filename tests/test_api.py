"""API tests: endpoints, strict input rules, and feature parity with training."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.serving.app import ALLOWED_VALUES, TrialInput, app, trial_to_features

MODEL_DIR = Path("models/serving")
CLEAN = Path("data/processed/trials_clean.parquet")
pytestmark = pytest.mark.skipif(
    not (MODEL_DIR / "model.txt").exists(), reason="needs exported model (dvc repro)"
)

TRIAL = {
    "phase": "PHASE2",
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


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:  # "with" runs the startup (model loading)
        yield c


def test_health(client):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["model_version"]
    assert body["lineage"]["risk_model"]["version"] == body["model_version"]


def test_every_prediction_carries_its_lineage(client):
    lineage = client.post("/predict", json=TRIAL).json()["lineage"]
    assert set(lineage) == {"git_sha", "data_version"}
    assert len(lineage["data_version"]) == 32  # the DVC md5 of the training features


def test_options_lists_allowed_values(client):
    body = client.get("/options").json()
    assert "PHASE2" in body["phase"]
    assert "DRUG" in body["intervention_types"]


def test_predict_returns_probability(client):
    response = client.post("/predict", json=TRIAL)
    assert response.status_code == 200
    assert 0.0 <= response.json()["risk_score"] <= 1.0


def test_predict_returns_duration_range(client):
    body = client.post("/predict", json=TRIAL).json()
    rng = body["months_range"]
    assert rng["low"] <= body["predicted_months"] <= rng["high"]
    assert rng["coverage"] == 0.5


def test_lowercase_input_gives_same_score(client):
    messy = TRIAL | {
        "phase": " phase2 ",
        "masking": "none",
        "intervention_types": ["drug"],
    }
    a = client.post("/predict", json=TRIAL).json()["risk_score"]
    b = client.post("/predict", json=messy).json()["risk_score"]
    assert a == b


@pytest.mark.parametrize(
    "change",
    [
        {"phase": "PHASE9"},  # unknown category
        {"min_age_years": -5},  # out of range
        {"intervention_types": []},  # empty list (never seen in training)
        {"intervention_types": ["MAGIC"]},  # unknown intervention type
        {"conditions": ["  "]},  # blank condition
        {"max_age_years": 10},  # max age below min age (18)
        {"why_stopped": "low enrollment"},  # unknown field (leakage attempt)
    ],
)
def test_invalid_input_is_rejected(client, change):
    assert client.post("/predict", json=TRIAL | change).status_code == 422


@pytest.mark.parametrize("field", ["allocation", "masking", "healthy_volunteers"])
def test_missing_required_field_is_rejected(client, field):
    trial = {k: v for k, v in TRIAL.items() if k != field}
    assert client.post("/predict", json=trial).status_code == 422


@pytest.mark.parametrize("top_k", [0, -1, 21])
def test_invalid_top_k_is_rejected(client, top_k):
    assert client.post(f"/explain?top_k={top_k}", json=TRIAL).status_code == 422


def test_explain_returns_top_features(client):
    body = client.post("/explain?top_k=3", json=TRIAL).json()
    assert len(body["top_features"]) == 3


def test_allowed_values_match_model_categories():
    """If retraining changes the categories, this test tells us to update the API."""
    model_cats = json.loads((MODEL_DIR / "model_meta.json").read_text())["categories"]
    for col, cats in model_cats.items():
        assert set(ALLOWED_VALUES[col]) == set(cats) - {"MISSING"}, col


def to_trial_input(row: dict) -> TrialInput:
    """A cleaned training row -> the API input (arrays -> lists)."""
    fields = {name: row[name] for name in TrialInput.model_fields}
    fields["intervention_types"] = list(row["intervention_types"])
    fields["conditions"] = list(row["conditions"])
    if isinstance(fields["max_age_years"], float) and np.isnan(fields["max_age_years"]):
        fields["max_age_years"] = None
    return TrialInput(**fields)


@pytest.mark.skipif(not CLEAN.exists(), reason="needs processed data (dvc repro)")
def test_api_features_match_training_features():
    """The API's feature code must give the same values as make_features (no skew)."""
    from src.features.build_features import make_features

    clean = pd.read_parquet(CLEAN)
    required = ["allocation", "masking", "primary_purpose", "sex", "min_age_years"]
    complete = clean.dropna(subset=required + ["healthy_volunteers"])
    complete = complete[complete["conditions"].apply(len) > 0]
    complete = complete[
        complete["max_age_years"].isna()
        | (complete["max_age_years"] >= complete["min_age_years"])
    ]
    sample = complete.sample(2000, random_state=0)
    expected = make_features(sample).reset_index(drop=True)
    names = json.loads((MODEL_DIR / "model_meta.json").read_text())["features"]
    for i, row in enumerate(sample.to_dict("records")):
        got = trial_to_features(to_trial_input(row), names)
        for name in names:
            want = expected.loc[i, name]
            if isinstance(want, str):
                assert got[name] == want, (name, got[name], want)
            else:
                value = np.nan if got[name] is None else got[name]
                assert np.isclose(value, want, equal_nan=True), (name, value, want)
