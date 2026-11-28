"""Build leakage-safe features: only information known on the day a trial starts."""

from pathlib import Path

import pandas as pd
import yaml

# Known only AFTER the start (or the label itself): never use as features
LEAKY_COLUMNS = [
    "overall_status",
    "why_stopped",
    "primary_completion_date",
    "enrollment_count",
    "enrollment_type",
    "ingested_at",
]
LABELS = ["is_failed", "enrollment_months"]
TARGET = "is_failed"
# Columns in the feature table that are NOT model inputs
NOT_FEATURES = ["nct_id", "start_date", *LABELS, "split"]
CATEGORICAL = [
    "phase",
    "sponsor_class",
    "allocation",
    "masking",
    "primary_purpose",
    "sex",
]
INTERVENTION_TYPES = [
    "DRUG",
    "BIOLOGICAL",
    "OTHER",
    "PROCEDURE",
    "DEVICE",
    "BEHAVIORAL",
    "RADIATION",
    "DIETARY_SUPPLEMENT",
]


def make_features(df: pd.DataFrame) -> pd.DataFrame:
    """One row per trial: id, start date (for the split), labels, and features."""
    out = df[["nct_id", "start_date", *LABELS]].copy()
    for col in CATEGORICAL:
        out[col] = df[col].fillna("MISSING")  # missing becomes its own category
    for t in INTERVENTION_TYPES:
        out[f"has_{t.lower()}"] = df["intervention_types"].apply(
            lambda ts, t=t: int(t in ts)
        )
    out["n_intervention_types"] = df["intervention_types"].apply(len)
    out["n_conditions"] = df["conditions"].apply(len)
    out["n_countries"] = df["countries"].apply(len)
    out["is_us"] = df["countries"].apply(lambda cs: int("United States" in cs))
    out["num_sites"] = df[
        "num_sites"
    ]  # residual leakage risk: sites can be added later
    out["min_age_years"] = df["min_age_years"]
    out["max_age_years"] = df["max_age_years"]  # NaN = no upper age limit
    out["has_max_age"] = df["max_age_years"].notna().astype(int)
    out["healthy_volunteers"] = df["healthy_volunteers"].astype(float)  # 1 / 0 / NaN
    return out


def assign_split(start_date: pd.Series, cfg: dict) -> pd.Series:
    """Chronological split by start year: train / val / test / future."""
    year = start_date.dt.year
    split = pd.Series("future", index=start_date.index)  # default: after the test years
    split[year <= cfg["train_end_year"]] = "train"
    split[year.between(cfg["train_end_year"] + 1, cfg["val_end_year"])] = "val"
    split[year.between(cfg["val_end_year"] + 1, cfg["test_end_year"])] = "test"
    return split


def main() -> None:
    """Read clean -> features + split -> save."""
    with open("params.yaml") as f:
        cfg = yaml.safe_load(f)["features"]

    features = make_features(pd.read_parquet(cfg["input_path"]))
    features["split"] = assign_split(features["start_date"], cfg)
    summary = features.groupby("split")["is_failed"].agg(
        trials="size", fail_rate="mean"
    )
    print(summary.round(3))

    Path(cfg["output_path"]).parent.mkdir(parents=True, exist_ok=True)
    features.to_parquet(cfg["output_path"], index=False)
    print(f"Saved {features.shape[0]} rows x {features.shape[1]} columns")


if __name__ == "__main__":
    main()
