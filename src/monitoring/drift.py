"""Data drift: do new trials still look like the trials the model was trained on? (PSI per feature)

PSI (Population Stability Index) compares the share of rows in each bucket of a feature:
    PSI = sum over buckets of (current share - reference share) * ln(current share / reference share)
Common reading: < 0.1 stable, 0.1-0.25 moderate shift, >= 0.25 significant drift.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from src.features.build_features import CATEGORICAL, NOT_FEATURES

EPS = 1e-4  # stands in for an empty bucket, so ln(0) never happens


def psi(ref_share: np.ndarray, cur_share: np.ndarray) -> float:
    """Population Stability Index of two bucket-share arrays (same buckets, same order)."""
    ref, cur = np.clip(ref_share, EPS, None), np.clip(cur_share, EPS, None)
    return float(np.sum((cur - ref) * np.log(cur / ref)))


def bucket_shares(
    ref: pd.Series, cur: pd.Series, categorical: bool, bins: int
) -> tuple:
    """Share of rows per bucket for both datasets, with the SAME buckets (missing = its own bucket)."""
    if (
        categorical or ref.nunique() <= bins
    ):  # categories, flags, small counts: one bucket per value
        ref_s = ref.astype(str).value_counts(
            normalize=True
        )  # NaN becomes the bucket "nan"
        cur_s = cur.astype(str).value_counts(normalize=True)
        buckets = ref_s.index.union(
            cur_s.index
        )  # a category never seen in training gets a bucket
        return (
            ref_s.reindex(buckets, fill_value=0).to_numpy(),
            cur_s.reindex(buckets, fill_value=0).to_numpy(),
        )
    # Numbers: bucket edges are the reference's deciles, so each bucket holds ~10% of training rows
    edges = np.unique(np.nanquantile(ref, np.linspace(0, 1, bins + 1)))
    edges[0], edges[-1] = -np.inf, np.inf

    def shares(x: pd.Series) -> np.ndarray:
        counts = pd.cut(x, edges).value_counts(sort=False).to_numpy()
        return np.append(counts, x.isna().sum()) / len(x)  # last bucket: missing values

    return shares(ref), shares(cur)


def level(score: float, cfg: dict) -> str:
    if score >= cfg["psi_drift"]:
        return "drift"
    return "moderate" if score >= cfg["psi_warn"] else "stable"


def drift_report(
    ref: pd.DataFrame, cur: pd.DataFrame, features: list, cfg: dict
) -> dict:
    """PSI for every model feature, and whether enough of them drifted to recommend retraining."""
    rows = []
    for col in features:
        r, c = bucket_shares(ref[col], cur[col], col in CATEGORICAL, cfg["bins"])
        score = psi(r, c)
        rows.append(
            {"feature": col, "psi": round(score, 4), "level": level(score, cfg)}
        )
    rows.sort(key=lambda row: -row["psi"])
    drifted = [row["feature"] for row in rows if row["level"] == "drift"]
    share = len(drifted) / len(features)
    return {
        "n_reference": len(ref),
        "n_current": len(cur),
        "drifted_features": drifted,
        "drifted_share": round(share, 3),
        "retrain_recommended": share >= cfg["max_drifted_share"],
        "features": rows,
    }


def to_html(report: dict, title: str) -> str:
    """A small, dependency-free HTML page: summary line + one table row per feature."""
    table = pd.DataFrame(report["features"]).to_html(index=False)
    verdict = (
        "RETRAIN RECOMMENDED" if report["retrain_recommended"] else "no retrain needed"
    )
    return (
        f"<html><head><meta charset='utf-8'><title>{title}</title></head><body>"
        f"<h1>{title}</h1><p>{report['n_reference']} reference vs {report['n_current']} current trials"
        f" | drifted features: {len(report['drifted_features'])} ({report['drifted_share']:.0%})"
        f" | <b>{verdict}</b></p>{table}</body></html>"
    )


def main() -> None:
    with open("params.yaml") as f:
        params = yaml.safe_load(f)
    cfg, drop = params["drift"], params["training"]["drop_features"]
    df = pd.read_parquet(cfg["features_path"])
    features = [
        c for c in df.columns if c not in NOT_FEATURES + drop
    ]  # same inputs as the model
    ref = df[df["split"] == cfg["reference_split"]]
    cur = df[df["split"] == cfg["current_split"]]
    report = drift_report(ref, cur, features, cfg)
    report |= {"reference": cfg["reference_split"], "current": cfg["current_split"]}
    Path(cfg["report_path"]).write_text(json.dumps(report, indent=2) + "\n")
    title = f"Data drift: {cfg['current_split']} vs {cfg['reference_split']} trials"
    Path(cfg["html_path"]).write_text(to_html(report, title))
    print(
        f"{title}: {len(report['drifted_features'])} of {len(features)} features drifted"
    )
    for row in report["features"][:5]:
        print(f"  {row['feature']:<24} PSI {row['psi']:.3f}  {row['level']}")
    print("retrain recommended:", report["retrain_recommended"])


if __name__ == "__main__":
    main()
