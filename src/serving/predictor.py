"""Serving predictor: numpy + lightgbm only. Rebuilds model inputs exactly like training."""

import json
import math
from pathlib import Path

import lightgbm as lgb
import numpy as np


def encode_row(record: dict, features: list[str], categories: dict) -> list[float]:
    """Feature dict -> numbers in training order. Missing or unknown values -> NaN."""
    row = []
    for name in features:
        value = record.get(name)
        if name in categories:
            cats = categories[name]
            row.append(float(cats.index(value)) if value in cats else math.nan)
        elif value is None:
            row.append(math.nan)
        else:
            row.append(float(value))
    return row


class RiskPredictor:
    """Loads model.txt + model_meta.json; predicts risk and explains single trials."""

    def __init__(self, model_dir: str | Path):
        model_dir = Path(model_dir)
        self.booster = lgb.Booster(model_file=str(model_dir / "model.txt"))
        self.meta = json.loads((model_dir / "model_meta.json").read_text())
        self.features = self.meta["features"]
        self.categories = self.meta["categories"]
        self.version = str(self.meta["model_version"])

    def to_row(self, record: dict) -> list[float]:
        """Feature dict -> numbers in training order (see encode_row)."""
        return encode_row(record, self.features, self.categories)

    def predict(self, records: list[dict]) -> np.ndarray:
        """Failure probability for each record."""
        return self.booster.predict(np.array([self.to_row(r) for r in records]))

    def explain(self, record: dict, top_k: int = 5) -> list[dict]:
        """Top features pushing this trial's risk up (+) or down (-), from SHAP values."""
        x = np.array([self.to_row(record)])
        # pred_contrib: one SHAP value per feature, plus a last "bias" column we drop
        contrib = self.booster.predict(x, pred_contrib=True)[0][:-1]
        pairs = zip(self.features, contrib)
        ranked = sorted(pairs, key=lambda p: abs(p[1]), reverse=True)
        return [
            {"feature": f, "value": record.get(f), "shap": round(float(c), 4)}
            for f, c in ranked[:top_k]
        ]


class DurationPredictor:
    """Loads duration_{low,median,high}.txt + duration_meta.json; predicts months + range."""

    def __init__(self, model_dir: str | Path):
        model_dir = Path(model_dir)
        self.meta = json.loads((model_dir / "duration_meta.json").read_text())
        self.features = self.meta["features"]
        self.categories = self.meta["categories"]
        self.version = str(self.meta["model_version"])
        self.boosters = {
            key: lgb.Booster(model_file=str(model_dir / f"duration_{key}.txt"))
            for key in ["low", "median", "high"]
        }

    def predict(self, records: list[dict]) -> dict:
        """Months for each record: middle estimate + range, with low <= median <= high."""
        x = np.array([encode_row(r, self.features, self.categories) for r in records])
        raw = np.column_stack(
            [np.expm1(self.boosters[k].predict(x)) for k in ["low", "median", "high"]]
        )
        low, median, high = np.sort(raw, axis=1).T  # quantile models can cross: sort
        return {"low": low, "median": median, "high": high}
