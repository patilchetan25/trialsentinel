"""Serving must give exactly the same predictions as the training pipeline."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.serving.predictor import DurationPredictor, RiskPredictor

MODEL_DIR = Path("models/serving")
FEATURES = Path("data/features/features.parquet")
needs_artifacts = pytest.mark.skipif(
    not (MODEL_DIR / "model.txt").exists() or not FEATURES.exists(),
    reason="needs local pipeline outputs (run dvc repro)",
)


@needs_artifacts
def test_serving_matches_training_pipeline():
    import mlflow

    mlflow.set_tracking_uri("sqlite:///mlflow.db")
    champion = mlflow.pyfunc.load_model("models:/trialsentinel-risk@champion")
    test = pd.read_parquet(FEATURES).query("split == 'test'")
    predictor = RiskPredictor(MODEL_DIR)
    served = predictor.predict(test[predictor.features].to_dict("records"))
    assert np.abs(served - np.asarray(champion.predict(test))).max() < 1e-9


@needs_artifacts
def test_unknown_category_does_not_crash():
    predictor = RiskPredictor(MODEL_DIR)
    record = {"phase": "PHASE9", "sponsor_class": "NEW_TYPE"}  # unseen values
    prob = predictor.predict([record])[0]
    assert 0.0 <= prob <= 1.0


@needs_artifacts
def test_explain_returns_top_features():
    predictor = RiskPredictor(MODEL_DIR)
    record = pd.read_parquet(FEATURES).iloc[0][predictor.features].to_dict()
    top = predictor.explain(record, top_k=3)
    assert len(top) == 3
    assert abs(top[0]["shap"]) >= abs(top[-1]["shap"])


@needs_artifacts
def test_duration_serving_matches_training_pipeline():
    import mlflow

    mlflow.set_tracking_uri("sqlite:///mlflow.db")
    champion = mlflow.pyfunc.load_model("models:/trialsentinel-duration@champion")
    test = pd.read_parquet(FEATURES).query(
        "split == 'test' and enrollment_months.notna()"
    )
    duration = DurationPredictor(MODEL_DIR)
    served = duration.predict(test[duration.features].to_dict("records"))
    trained = np.asarray(champion.predict(test))
    assert np.abs(served["median"] - trained).max() < 1e-6
    assert (served["low"] <= served["median"]).all()
    assert (served["median"] <= served["high"]).all()
