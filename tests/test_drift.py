"""Drift detection (PSI) and the retrain decision, on small made-up data."""

import numpy as np
import pandas as pd

from src.monitoring.drift import bucket_shares, drift_report, psi
from src.monitoring.retrain import plan

CFG = {"bins": 10, "psi_warn": 0.1, "psi_drift": 0.25, "max_drifted_share": 0.5}
rng = np.random.default_rng(42)


def numeric_psi(ref, cur):
    return psi(
        *bucket_shares(pd.Series(ref), pd.Series(cur), categorical=False, bins=10)
    )


def test_same_distribution_is_stable_and_a_shift_is_drift():
    ref = rng.normal(0, 1, 5000)
    assert numeric_psi(ref, rng.normal(0, 1, 5000)) < 0.1  # new sample, same population
    assert numeric_psi(ref, rng.normal(1, 1, 5000)) >= 0.25  # mean moved by one std


def test_a_category_never_seen_in_training_is_counted():
    ref = pd.Series(["PHASE2"] * 50 + ["PHASE3"] * 50)
    cur = pd.Series(["PHASE2"] * 50 + ["NEW_PHASE"] * 50)
    score = psi(*bucket_shares(ref, cur, categorical=True, bins=10))
    assert np.isfinite(score) and score >= 0.25


def test_missing_values_are_their_own_bucket():
    ref = pd.Series(rng.normal(50, 10, 1000))
    cur = ref.copy()
    cur[:500] = np.nan  # half the values went missing: that is drift too
    assert numeric_psi(ref, cur) >= 0.25


def test_report_recommends_retraining_when_enough_features_drift():
    ref = pd.DataFrame({"a": rng.normal(0, 1, 2000), "b": rng.normal(0, 1, 2000)})
    cur_stable = pd.DataFrame(
        {"a": rng.normal(0, 1, 2000), "b": rng.normal(0, 1, 2000)}
    )
    cur_shift = cur_stable.assign(a=rng.normal(2, 1, 2000))  # 1 of 2 features drifts
    assert not drift_report(ref, cur_stable, ["a", "b"], CFG)["retrain_recommended"]
    report = drift_report(ref, cur_shift, ["a", "b"], CFG)
    assert report["drifted_features"] == ["a"] and report["retrain_recommended"]


def test_retrain_plan_follows_the_report_and_the_flags():
    calm, drifted = {"retrain_recommended": False}, {"retrain_recommended": True}
    assert plan(calm, force=False, refresh_data=False) == []
    assert plan(drifted, force=False, refresh_data=False) == [
        ["dvc", "repro", "export"]
    ]
    assert plan(calm, force=True, refresh_data=False) == [["dvc", "repro", "export"]]
    steps = plan(drifted, force=False, refresh_data=True)
    assert steps[0][-1] == "ingest" and steps[-1] == ["dvc", "repro", "export"]
