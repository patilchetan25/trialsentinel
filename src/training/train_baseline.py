"""Baseline model: logistic regression on the leakage-safe features."""

import json
from pathlib import Path

import joblib
import mlflow
import pandas as pd
import yaml
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.pipeline import Pipeline, make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from src.features.build_features import CATEGORICAL

NOT_FEATURES = ["nct_id", "start_date", "is_failed", "enrollment_months", "split"]
TARGET = "is_failed"


def build_model(numeric: list[str], cfg: dict) -> Pipeline:
    """Preprocessing + logistic regression in one object (same steps in train and serve)."""
    prep = ColumnTransformer(
        [
            ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
            (
                "num",
                make_pipeline(
                    SimpleImputer(strategy="median", add_indicator=True),
                    StandardScaler(),
                ),
                numeric,
            ),
        ]
    )
    clf = LogisticRegression(max_iter=cfg["max_iter"], random_state=cfg["random_state"])
    return Pipeline([("prep", prep), ("clf", clf)])


def evaluate(y_true: pd.Series, y_prob) -> dict:
    """Ranking (ROC-AUC, PR-AUC) and calibration (Brier) metrics."""
    return {
        "roc_auc": round(roc_auc_score(y_true, y_prob), 4),
        "pr_auc": round(average_precision_score(y_true, y_prob), 4),
        "brier": round(brier_score_loss(y_true, y_prob), 4),
        "base_rate": round(float(y_true.mean()), 4),
        "mean_pred": round(float(y_prob.mean()), 4),
    }


def main() -> None:
    """Train on train, measure on train/val/test, save model + metrics."""
    with open("params.yaml") as f:
        params = yaml.safe_load(f)
    cfg, drop = params["baseline"], params["training"]["drop_features"]

    df = pd.read_parquet(cfg["features_path"])
    numeric = [c for c in df.columns if c not in NOT_FEATURES + CATEGORICAL + drop]
    features = CATEGORICAL + numeric

    mlflow.set_tracking_uri("sqlite:///mlflow.db")
    mlflow.set_experiment("trialsentinel-risk")
    with mlflow.start_run(run_name="baseline"):
        mlflow.log_params(cfg | {"drop_features": drop})
        train = df[df["split"] == "train"]
        model = build_model(numeric, cfg)
        model.fit(train[features], train[TARGET])

        metrics = {}
        for split in ["train", "val", "test"]:
            part = df[df["split"] == split]
            prob = model.predict_proba(part[features])[:, 1]
            metrics[split] = evaluate(part[TARGET], prob)
            mlflow.log_metrics({f"{split}_{k}": v for k, v in metrics[split].items()})
            print(split, metrics[split])

    for path in [cfg["model_path"], cfg["metrics_path"]]:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(model, cfg["model_path"])
    with open(cfg["metrics_path"], "w") as f:
        json.dump(metrics, f, indent=2)


if __name__ == "__main__":
    main()
