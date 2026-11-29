"""Serving predictor: numpy + lightgbm only. Rebuilds model inputs exactly like training."""

import json
import math
from pathlib import Path

import lightgbm as lgb
import numpy as np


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
        """Feature dict -> numbers in training order. Missing or unknown values -> NaN."""
        row = []
        for name in self.features:
            value = record.get(name)
            if name in self.categories:
                cats = self.categories[name]
                row.append(float(cats.index(value)) if value in cats else math.nan)
            elif value is None:
                row.append(math.nan)
            else:
                row.append(float(value))
        return row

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
