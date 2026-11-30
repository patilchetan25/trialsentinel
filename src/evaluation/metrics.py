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


def evaluate_regression(y_true: pd.Series, y_pred) -> dict:
    """Errors in months: average, typical (median), and share within 6 months."""
    err = (pd.Series(y_pred, index=y_true.index) - y_true).abs()
    return {
        "mae_months": round(float(err.mean()), 2),
        "median_ae_months": round(float(err.median()), 2),
        "within_6_months": round(float((err <= 6).mean()), 4),
        "mean_true": round(float(y_true.mean()), 2),
        "mean_pred": round(float(pd.Series(y_pred).mean()), 2),
    }
