"""The API's input contract: what a trial looks like on its start day (pydantic only, no models).

Kept apart from app.py so other services (the agent service) can reuse it without loading LightGBM.
"""

from datetime import date
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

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


class NewTrial(BaseModel):
    """A new trial for a report: start-day features (same contract as /predict), its text and start date."""

    model_config = ConfigDict(extra="forbid")

    trial: TrialInput
    title: str = Field(min_length=5)
    description: str = Field(min_length=20)  # used to search for similar earlier trials
    start_date: date  # only trials that started before this date are used as evidence
