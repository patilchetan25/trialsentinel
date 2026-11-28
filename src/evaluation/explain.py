"""Explain the champion model: SHAP feature effects and probability calibration."""

import json
from pathlib import Path

import matplotlib.pyplot as plt
import mlflow
import numpy as np
import pandas as pd
import shap
import yaml

from src.training.train_lgbm import to_category


def load_champion(name: str) -> dict:
    """The bundle (model, features, categories) behind the @champion alias."""
    mlflow.set_tracking_uri("sqlite:///mlflow.db")
    model = mlflow.pyfunc.load_model(f"models:/{name}@champion")
    return model.unwrap_python_model().bundle


def global_importance(values: np.ndarray, features: list[str]) -> dict:
    """Share of total impact per feature: mean |SHAP|, normalized to sum to 1."""
    imp = pd.Series(np.abs(values).mean(axis=0), index=features)
    return (imp / imp.sum()).sort_values(ascending=False).round(4).to_dict()


def category_effects(values, test: pd.DataFrame, features: list[str], columns) -> dict:
    """For each category: how many trials, average SHAP push, real failure rate."""
    effects = {}
    for col in columns:
        table = pd.DataFrame(
            {
                "value": test[col].astype(str).values,
                "shap": values[:, features.index(col)],
                "failed": test["is_failed"].values,
            }
        )
        summary = table.groupby("value").agg(
            trials=("shap", "size"),
            mean_shap=("shap", "mean"),
            fail_rate=("failed", "mean"),
        )
        effects[col] = summary.round(3).to_dict("index")
    return effects


def calibration(y_true: pd.Series, y_prob: np.ndarray, bins: int) -> list[dict]:
    """Sort trials into equal-size risk groups; compare predicted vs real failure rate."""
    table = pd.DataFrame({"predicted": y_prob, "observed": y_true.values})
    table["group"] = pd.qcut(table["predicted"], bins, labels=False, duplicates="drop")
    summary = table.groupby("group").agg(
        trials=("observed", "size"),
        predicted=("predicted", "mean"),
        observed=("observed", "mean"),
    )
    return summary.round(3).to_dict("records")


def main() -> None:
    """Explain the champion on the test set; save a JSON report and a SHAP plot."""
    with open("params.yaml") as f:
        cfg = yaml.safe_load(f)["explain"]

    bundle = load_champion(cfg["model_name"])
    features, model = bundle["features"], bundle["model"]
    df = pd.read_parquet(cfg["features_path"])
    test = df[df["split"] == "test"]
    x = to_category(test[features], bundle["categories"])

    values = shap.TreeExplainer(model)(x).values
    prob = model.predict_proba(x)[:, 1]
    report = {
        "importance": global_importance(values, features),
        "category_effects": category_effects(
            values, test, features, cfg["category_columns"]
        ),
        "calibration": calibration(test["is_failed"], prob, cfg["calibration_bins"]),
    }
    Path(cfg["report_path"]).parent.mkdir(parents=True, exist_ok=True)
    with open(cfg["report_path"], "w") as f:
        json.dump(report, f, indent=2)

    # Beeswarm plot: categories are drawn by their code (color order is not meaningful)
    codes = x.assign(**{c: x[c].cat.codes for c in bundle["categories"]})
    explanation = shap.Explanation(values, data=codes.values, feature_names=features)
    shap.plots.beeswarm(explanation, max_display=12, show=False)
    Path(cfg["plot_path"]).parent.mkdir(parents=True, exist_ok=True)
    plt.tight_layout()
    plt.savefig(cfg["plot_path"], dpi=120)
    print("top features:", list(report["importance"].items())[:5])
    print(
        "calibration (lowest, highest group):",
        report["calibration"][0],
        report["calibration"][-1],
    )


if __name__ == "__main__":
    main()
