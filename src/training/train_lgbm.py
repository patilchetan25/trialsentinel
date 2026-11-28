"""Main model: LightGBM with early stopping; every run is logged to MLflow."""

import json
from pathlib import Path

import joblib
import lightgbm as lgb
import mlflow
import pandas as pd
import yaml

from src.features.build_features import CATEGORICAL
from src.training.train_baseline import NOT_FEATURES, TARGET, evaluate


def to_category(df: pd.DataFrame, categories: dict) -> pd.DataFrame:
    """Give categorical columns exactly the categories seen in training."""
    df = df.copy()
    for col, cats in categories.items():
        df[col] = pd.Categorical(df[col], categories=cats)
    return df


class RiskModel(mlflow.pyfunc.PythonModel):
    """Wraps the bundle so serving gets probabilities from raw feature columns."""

    def load_context(self, context):
        self.bundle = joblib.load(context.artifacts["bundle"])

    def predict(self, context, model_input, params=None):
        b = self.bundle
        x = to_category(model_input[b["features"]], b["categories"])
        return b["model"].predict_proba(x)[:, 1]


def train(df: pd.DataFrame, features: list[str], cfg: dict):
    """Fit on train, stop early on val. Returns (model, categories)."""
    train_df, val_df = df[df["split"] == "train"], df[df["split"] == "val"]
    categories = {c: sorted(train_df[c].unique()) for c in CATEGORICAL}
    model = lgb.LGBMClassifier(**cfg["model"], verbose=-1)
    model.fit(
        to_category(train_df[features], categories),
        train_df[TARGET],
        eval_X=to_category(val_df[features], categories),
        eval_y=val_df[TARGET],
        eval_metric="auc",
        callbacks=[lgb.early_stopping(cfg["early_stopping_rounds"], verbose=False)],
    )
    return model, categories


def main() -> None:
    """Train, evaluate on train/val/test, log to MLflow, save model + metrics."""
    with open("params.yaml") as f:
        params = yaml.safe_load(f)
    cfg, drop = params["lgbm"], params["training"]["drop_features"]

    df = pd.read_parquet(cfg["features_path"])
    features = [c for c in df.columns if c not in NOT_FEATURES + drop]

    # Local tracking for now; SageMaker serverless MLflow later
    mlflow.set_tracking_uri("sqlite:///mlflow.db")
    mlflow.set_experiment("trialsentinel-risk")
    with mlflow.start_run(run_name="lgbm"):
        mlflow.log_params(cfg["model"] | {"drop_features": drop})
        model, categories = train(df, features, cfg)
        mlflow.log_metric("best_iteration", model.best_iteration_)

        metrics = {}
        for split in ["train", "val", "test"]:
            part = df[df["split"] == split]
            prob = model.predict_proba(to_category(part[features], categories))[:, 1]
            metrics[split] = evaluate(part[TARGET], prob)
            mlflow.log_metrics({f"{split}_{k}": v for k, v in metrics[split].items()})
            print(split, metrics[split])

        for path in [cfg["model_path"], cfg["metrics_path"]]:
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        # Save everything serving needs: the model, the feature order, the categories
        bundle = {"model": model, "features": features, "categories": categories}
        joblib.dump(bundle, cfg["model_path"])
        with open(cfg["metrics_path"], "w") as f:
            json.dump(metrics, f, indent=2)
        mlflow.pyfunc.log_model(
            name="model",
            python_model=RiskModel(),
            artifacts={"bundle": cfg["model_path"]},
            code_paths=["src"],
        )
        Path(cfg["run_id_path"]).write_text(mlflow.active_run().info.run_id)


if __name__ == "__main__":
    main()
