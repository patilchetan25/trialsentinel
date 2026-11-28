"""Model metrics shared by every model: ranking (ROC-AUC, PR-AUC) and calibration (Brier)."""

import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score


def evaluate(y_true: pd.Series, y_prob) -> dict:
    """Ranking (ROC-AUC, PR-AUC) and calibration (Brier) metrics."""
    return {
        "roc_auc": round(roc_auc_score(y_true, y_prob), 4),
        "pr_auc": round(average_precision_score(y_true, y_prob), 4),
        "brier": round(brier_score_loss(y_true, y_prob), 4),
        "base_rate": round(float(y_true.mean()), 4),
        "mean_pred": round(float(y_prob.mean()), 4),
    }
