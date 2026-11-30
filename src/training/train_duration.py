"""Enrollment-duration model: months from start to primary completion (completed trials only)."""

import json
from pathlib import Path

import joblib
import lightgbm as lgb
import mlflow
import numpy as np
import pandas as pd
import yaml

from src.evaluation.metrics import evaluate_regression
from src.features.build_features import CATEGORICAL, NOT_FEATURES
from src.training.train_lgbm import to_category

TARGET = "enrollment_months"


def train(df: pd.DataFrame, features: list[str], cfg: dict):
    """Fit on log(1 + months); stop early on validation. Returns (model, categories)."""
    train_df, val_df = df[df["split"] == "train"], df[df["split"] == "val"]
    categories = {c: sorted(train_df[c].unique()) for c in CATEGORICAL}
    model = lgb.LGBMRegressor(**cfg["model"], verbose=-1)
    model.fit(
        to_category(train_df[features], categories),
        np.log1p(train_df[TARGET]),  # long right tail -> learn on log scale
        eval_X=to_category(val_df[features], categories),
        eval_y=np.log1p(val_df[TARGET]),
        callbacks=[lgb.early_stopping(cfg["early_stopping_rounds"], verbose=False)],
    )
    return model, categories


def main() -> None:
    """Train, compare with a median baseline on every split, log to MLflow, save."""
    with open("params.yaml") as f:
        params = yaml.safe_load(f)
    cfg, drop = params["duration"], params["training"]["drop_features"]

    df = pd.read_parquet(cfg["features_path"])
    df = df[df[TARGET].notna()]  # only completed trials have a duration
    features = [c for c in df.columns if c not in NOT_FEATURES + drop]
    baseline_months = float(df.loc[df["split"] == "train", TARGET].median())

    mlflow.set_tracking_uri("sqlite:///mlflow.db")
    mlflow.set_experiment("trialsentinel-duration")
    with mlflow.start_run(run_name="lgbm_duration"):
        mlflow.log_params(cfg["model"] | {"drop_features": drop, "target": "log1p"})
        model, categories = train(df, features, cfg)
        mlflow.log_metric("best_iteration", model.best_iteration_)

        metrics = {"baseline_months": baseline_months}
        for split in ["train", "val", "test"]:
            part = df[df["split"] == split]
            pred = np.expm1(model.predict(to_category(part[features], categories)))
            base = np.full(len(part), baseline_months)
            metrics[split] = evaluate_regression(part[TARGET], pred)
            metrics[f"{split}_baseline"] = evaluate_regression(part[TARGET], base)
            mlflow.log_metrics({f"{split}_{k}": v for k, v in metrics[split].items()})
            print(
                split,
                metrics[split],
                "| baseline MAE",
                metrics[f"{split}_baseline"]["mae_months"],
            )

        for path in [cfg["model_path"], cfg["metrics_path"]]:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        bundle = {"model": model, "features": features, "categories": categories}
        joblib.dump(bundle, cfg["model_path"])
        with open(cfg["metrics_path"], "w") as f:
            json.dump(metrics, f, indent=2)


if __name__ == "__main__":
    main()
