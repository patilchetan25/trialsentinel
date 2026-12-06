"""TrialSentinel API: failure-risk prediction and explanation for one trial."""

import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Query, Request

from src.serving.artifacts import load_lineage, resolve_model_dir
from src.serving.predictor import DurationPredictor, RiskPredictor
from src.serving.schemas import ALLOWED_VALUES, CATEGORICAL, TrialInput


def duration_estimate(duration: DurationPredictor, features: dict) -> dict:
    """Middle estimate + 'likely' range in months (only meaningful if the trial completes)."""
    months = duration.predict([features])
    low_q, high_q = duration.meta["range_quantiles"]
    return {
        "predicted_months": round(float(months["median"][0]), 1),
        "months_range": {
            "low": round(float(months["low"][0]), 1),
            "high": round(float(months["high"][0]), 1),
            "coverage": round(high_q - low_q, 2),
        },
        "duration_model_version": duration.version,
    }


def trial_to_features(trial: TrialInput, feature_names: list[str]) -> dict:
    """Same logic as make_features in src/features/build_features.py (parity-tested)."""
    raw = trial.model_dump()
    features = {col: raw[col] for col in CATEGORICAL}
    types = set(trial.intervention_types)
    for name in feature_names:
        if name.startswith("has_") and name != "has_max_age":
            features[name] = int(name.removeprefix("has_").upper() in types)
    features["n_intervention_types"] = len(types)
    features["n_conditions"] = len(trial.conditions)
    features["min_age_years"] = trial.min_age_years
    features["max_age_years"] = trial.max_age_years  # None = no upper age limit
    features["has_max_age"] = int(trial.max_age_years is not None)
    features["healthy_volunteers"] = float(trial.healthy_volunteers)
    return features


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Load the model once at startup, not on every request (from S3 on AWS, from disk locally)."""
    model_dir = resolve_model_dir()
    app.state.predictor = RiskPredictor(model_dir)
    app.state.duration = DurationPredictor(model_dir)
    app.state.lineage = load_lineage(model_dir)
    yield


app = FastAPI(title="TrialSentinel API", version="0.4.0", lifespan=lifespan)


def short_lineage(request: Request) -> dict:
    """Code and data version for every answer (the model version is a field of its own)."""
    lineage = request.app.state.lineage
    return {"git_sha": lineage["git_sha"], "data_version": lineage["data_version"]}


@app.get("/health")
def health(request: Request) -> dict:
    """Is the API up, and which model is it serving?"""
    return {
        "status": "ok",
        "model_version": request.app.state.predictor.version,
        "duration_model_version": request.app.state.duration.version,
        "lineage": request.app.state.lineage,
    }


@app.get("/options")
def options() -> dict:
    """Allowed values for every dropdown field (the UI builds its menus from this)."""
    return ALLOWED_VALUES


@app.post("/predict")
def predict(trial: TrialInput, request: Request) -> dict:
    """Failure-risk score + enrollment duration estimate (if the trial completes)."""
    predictor = request.app.state.predictor
    features = trial_to_features(trial, predictor.features)
    return {
        "request_id": str(uuid.uuid4()),
        "risk_score": round(float(predictor.predict([features])[0]), 4),
        "model_version": predictor.version,
        **duration_estimate(request.app.state.duration, features),
        "lineage": short_lineage(request),
    }


@app.post("/explain")
def explain(
    trial: TrialInput, request: Request, top_k: int = Query(5, ge=1, le=20)
) -> dict:
    """Risk score plus the features that pushed it up (+) or down (-)."""
    predictor = request.app.state.predictor
    features = trial_to_features(trial, predictor.features)
    return {
        "request_id": str(uuid.uuid4()),
        "risk_score": round(float(predictor.predict([features])[0]), 4),
        "model_version": predictor.version,
        "top_features": predictor.explain(features, top_k=top_k),
        "lineage": short_lineage(request),
    }
