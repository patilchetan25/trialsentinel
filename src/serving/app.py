"""TrialSentinel API: failure-risk prediction and explanation for one trial."""

import os
import uuid
from contextlib import asynccontextmanager
from typing import Literal, get_args

from fastapi import FastAPI, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.serving.predictor import DurationPredictor, RiskPredictor

# Allowed values = the categories the model saw in training ("MISSING" is not allowed)
Phase = Literal["PHASE2", "PHASE3", "PHASE2/PHASE3"]
SponsorClass = Literal[
    "INDUSTRY", "OTHER", "NIH", "FED", "OTHER_GOV", "NETWORK", "INDIV", "UNKNOWN"
]
Allocation = Literal["RANDOMIZED", "NON_RANDOMIZED", "NA"]
Masking = Literal["NONE", "SINGLE", "DOUBLE", "TRIPLE", "QUADRUPLE"]
PrimaryPurpose = Literal[
    "TREATMENT",
    "PREVENTION",
    "SUPPORTIVE_CARE",
    "DIAGNOSTIC",
    "BASIC_SCIENCE",
    "HEALTH_SERVICES_RESEARCH",
    "SCREENING",
    "DEVICE_FEASIBILITY",
    "ECT",
    "OTHER",
]
Sex = Literal["ALL", "FEMALE", "MALE"]
InterventionType = Literal[
    "DRUG",
    "BIOLOGICAL",
    "DEVICE",
    "PROCEDURE",
    "BEHAVIORAL",
    "RADIATION",
    "DIETARY_SUPPLEMENT",
    "COMBINATION_PRODUCT",
    "GENETIC",
    "DIAGNOSTIC_TEST",
    "OTHER",
]
CATEGORICAL = [
    "phase",
    "sponsor_class",
    "allocation",
    "masking",
    "primary_purpose",
    "sex",
]


class TrialInput(BaseModel):
    """What is known about a trial on its start day. Strict: every rule is enforced."""

    model_config = ConfigDict(
        extra="forbid"
    )  # unknown fields (e.g. why_stopped) -> 422

    phase: Phase
    sponsor_class: SponsorClass
    allocation: Allocation
    masking: Masking
    primary_purpose: PrimaryPurpose
    sex: Sex
    intervention_types: list[InterventionType] = Field(min_length=1)
    conditions: list[str] = Field(min_length=1, examples=[["Breast Cancer"]])
    min_age_years: float = Field(ge=0, le=150)
    max_age_years: float | None = Field(default=None, ge=0, le=150)  # None = no limit
    healthy_volunteers: bool

    @field_validator(*CATEGORICAL, mode="before")
    @classmethod
    def normalize_category(cls, value):
        """'  phase2 ' -> 'PHASE2' before checking the allowed list."""
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("intervention_types", mode="before")
    @classmethod
    def normalize_interventions(cls, value):
        if not isinstance(value, list):
            return value
        return [v.strip().upper() if isinstance(v, str) else v for v in value]

    @field_validator("conditions")
    @classmethod
    def conditions_not_blank(cls, value: list[str]) -> list[str]:
        cleaned = [c.strip() for c in value if c.strip()]
        if not cleaned:
            raise ValueError("at least one non-empty condition is required")
        return cleaned

    @model_validator(mode="after")
    def ages_in_order(self):
        if self.max_age_years is not None and self.max_age_years < self.min_age_years:
            raise ValueError("max_age_years must be >= min_age_years")
        return self


ALLOWED_VALUES = {
    "phase": list(get_args(Phase)),
    "sponsor_class": list(get_args(SponsorClass)),
    "allocation": list(get_args(Allocation)),
    "masking": list(get_args(Masking)),
    "primary_purpose": list(get_args(PrimaryPurpose)),
    "sex": list(get_args(Sex)),
    "intervention_types": list(get_args(InterventionType)),
}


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
    """Load the model once at startup, not on every request."""
    model_dir = os.getenv("MODEL_DIR", "models/serving")
    app.state.predictor = RiskPredictor(model_dir)
    app.state.duration = DurationPredictor(model_dir)
    yield


app = FastAPI(title="TrialSentinel API", version="0.3.0", lifespan=lifespan)


@app.get("/health")
def health(request: Request) -> dict:
    """Is the API up, and which model is it serving?"""
    return {
        "status": "ok",
        "model_version": request.app.state.predictor.version,
        "duration_model_version": request.app.state.duration.version,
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
    }
