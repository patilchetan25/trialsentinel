"""Enrollment-duration models: months from start to primary completion (completed trials only).

Three LightGBM models on log(1 + months): a middle estimate and two quantiles for an honest range.
"""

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


class DurationModel(mlflow.pyfunc.PythonModel):
    """Wraps the bundle so the registry model returns the middle estimate in months."""

    def load_context(self, context):
        self.bundle = joblib.load(context.artifacts["bundle"])

    def predict(self, context, model_input, params=None):
        b = self.bundle
        x = to_category(model_input[b["features"]], b["categories"])
        return np.expm1(b["models"]["median"].predict(x))


def fit_one(df, features, categories, cfg, extra_params) -> lgb.LGBMRegressor:
    """Fit one model on log(1 + months); stop early on validation."""
    train_df, val_df = df[df["split"] == "train"], df[df["split"] == "val"]
    model = lgb.LGBMRegressor(**cfg["model"], **extra_params, verbose=-1)
    model.fit(
        to_category(train_df[features], categories),
        np.log1p(train_df[TARGET]),  # long right tail -> learn on log scale
        eval_X=to_category(val_df[features], categories),
        eval_y=np.log1p(val_df[TARGET]),
        callbacks=[lgb.early_stopping(cfg["early_stopping_rounds"], verbose=False)],
    )
    return model


def train(df: pd.DataFrame, features: list[str], cfg: dict):
    """Middle estimate (L2 on log scale) + low/high quantile models. Returns (models, cats)."""
    train_df = df[df["split"] == "train"]
    categories = {c: sorted(train_df[c].unique()) for c in CATEGORICAL}
    low_q, high_q = cfg["range_quantiles"]
    models = {
        "median": fit_one(df, features, categories, cfg, {}),
        "low": fit_one(
            df, features, categories, cfg, {"objective": "quantile", "alpha": low_q}
        ),
        "high": fit_one(
            df, features, categories, cfg, {"objective": "quantile", "alpha": high_q}
        ),
    }
    return models, categories


def predict_months(models: dict, x: pd.DataFrame) -> dict:
    """Months for each model; sorted per trial so low <= median <= high always holds."""
    raw = np.column_stack(
        [np.expm1(models[k].predict(x)) for k in ["low", "median", "high"]]
    )
    low, median, high = np.sort(raw, axis=1).T
    return {"low": low, "median": median, "high": high}


def range_metrics(y_true: pd.Series, months: dict) -> dict:
    """Coverage = how often the real duration falls inside [low, high]."""
    y = y_true.to_numpy()
    inside = (y >= months["low"]) & (y <= months["high"])
    return {
        "range_coverage": round(float(inside.mean()), 4),
        "range_width_median_months": round(
            float(np.median(months["high"] - months["low"])), 2
        ),
    }


def main() -> None:
    """Train, compare with a median baseline, check range coverage, log to MLflow, save."""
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
        mlflow.log_params(
            cfg["model"]
            | {
                "drop_features": drop,
                "target": "log1p",
                "range": cfg["range_quantiles"],
            }
        )
        models, categories = train(df, features, cfg)

        metrics = {"baseline_months": baseline_months}
        for split in ["train", "val", "test"]:
            part = df[df["split"] == split]
            months = predict_months(models, to_category(part[features], categories))
            base = np.full(len(part), baseline_months)
            metrics[split] = evaluate_regression(part[TARGET], months["median"])
            metrics[split] |= range_metrics(part[TARGET], months)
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
        bundle = {
            "models": models,
            "features": features,
            "categories": categories,
            "range_quantiles": cfg["range_quantiles"],
        }
        joblib.dump(bundle, cfg["model_path"])
        with open(cfg["metrics_path"], "w") as f:
            json.dump(metrics, f, indent=2)
        mlflow.pyfunc.log_model(
            name="model",
            python_model=DurationModel(),
            artifacts={"bundle": cfg["model_path"]},
            code_paths=["src"],
        )
        Path(cfg["run_id_path"]).write_text(mlflow.active_run().info.run_id)


if __name__ == "__main__":
    main()
