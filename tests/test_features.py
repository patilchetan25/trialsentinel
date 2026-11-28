"""Tests for feature building. The most important one: no leakage."""

import pandas as pd

from src.features.build_features import LEAKY_COLUMNS, assign_split, make_features


def tiny_clean_table() -> pd.DataFrame:
    """Two fake cleaned trials with every column the real clean table has."""
    return pd.DataFrame(
        {
            "nct_id": ["NCT00000001", "NCT00000002"],
            "overall_status": ["COMPLETED", "TERMINATED"],
            "start_date": pd.to_datetime(["2010-01-01", "2017-06-01"]),
            "primary_completion_date": pd.to_datetime(["2012-01-01", None]),
            "why_stopped": [None, "Low enrollment"],
            "sponsor_class": ["INDUSTRY", None],
            "conditions": [["Asthma"], ["Cancer", "Pain"]],
            "intervention_types": [["DRUG"], ["DEVICE", "DRUG"]],
            "allocation": ["RANDOMIZED", "NA"],
            "masking": ["DOUBLE", None],
            "primary_purpose": ["TREATMENT", "TREATMENT"],
            "enrollment_count": [120.0, 15.0],
            "enrollment_type": ["ACTUAL", "ACTUAL"],
            "num_sites": [3, 1],
            "countries": [["United States"], ["France"]],
            "sex": ["ALL", "FEMALE"],
            "healthy_volunteers": [False, None],
            "ingested_at": pd.Timestamp.now(tz="UTC"),
            "min_age_years": [18.0, 0.5],
            "max_age_years": [65.0, None],
            "phase": ["PHASE2", "PHASE3"],
            "is_failed": [0, 1],
            "enrollment_months": [24.0, None],
        }
    )


def test_no_leaky_columns_in_features():
    features = make_features(tiny_clean_table())
    leaked = [c for c in LEAKY_COLUMNS if c in features.columns]
    assert leaked == [], f"Leaky columns reached the features: {leaked}"


def test_missing_category_becomes_missing():
    features = make_features(tiny_clean_table())
    assert features.loc[1, "sponsor_class"] == "MISSING"


def test_split_by_start_year():
    cfg = {"train_end_year": 2013, "val_end_year": 2015, "test_end_year": 2018}
    split = assign_split(tiny_clean_table()["start_date"], cfg)
    assert split.tolist() == ["train", "test"]
