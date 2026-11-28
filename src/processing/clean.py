"""Clean validated trials: proper types, usable rows only, and the labels."""

from pathlib import Path

import pandas as pd
import yaml

# How many years one unit is. Keys are singular: "Years" -> "year"
AGE_UNIT_IN_YEARS = {
    "year": 1,
    "month": 1 / 12,
    "week": 1 / 52.18,
    "day": 1 / 365.25,
    "hour": 1 / 8766,
    "minute": 1 / 525960,
}


def parse_partial_date(s: pd.Series) -> pd.Series:
    """'2020-08' -> 2020-08-01, '2020-08-22' -> 2020-08-22, missing stays missing."""
    full = s.where(s.str.len() != 7, s + "-01")  # month-only: assume the 1st
    return pd.to_datetime(full, format="%Y-%m-%d")


def age_to_years(s: pd.Series) -> pd.Series:
    """'18 Years' -> 18.0, '6 Months' -> 0.5, missing stays missing."""
    parts = s.str.split(" ", n=1, expand=True)  # "6 Months" -> ["6", "Months"]
    number = pd.to_numeric(parts[0])
    unit = parts[1].str.lower().str.rstrip("s")  # "Months" -> "month"
    return (number * unit.map(AGE_UNIT_IN_YEARS)).round(2)


def clean(df: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    """Convert types, keep usable rows, and add the labels."""
    df = df.copy()
    df["start_date"] = parse_partial_date(df["start_date"])
    df["primary_completion_date"] = parse_partial_date(df["primary_completion_date"])
    df["min_age_years"] = age_to_years(df["min_age"])
    df["max_age_years"] = age_to_years(df["max_age"])
    df["phase"] = df["phases"].apply(
        "/".join
    )  # ["PHASE2", "PHASE3"] -> "PHASE2/PHASE3"

    # Keep only rows we can use
    download_time = df["ingested_at"].dt.tz_convert(None)  # UTC, without timezone label
    keep = (
        df["start_date"].notna()  # can't place it in time without a start date
        & (df["start_date"].dt.year >= cfg["min_start_year"])
        & (df["start_date"] <= download_time)  # no future start dates
        & df["phase"].isin(cfg["allowed_phases"])
    )
    df = df[keep]

    # Labels: what the models will learn to predict
    df["is_failed"] = df["overall_status"].isin(["TERMINATED", "WITHDRAWN"]).astype(int)
    months = (df["primary_completion_date"] - df["start_date"]).dt.days / 30.44
    usable = (df["overall_status"] == "COMPLETED") & (months > 0)
    df["enrollment_months"] = months.where(usable).round(1)
    return df.drop(columns=["phases", "min_age", "max_age"])  # replaced by new columns


def main() -> None:
    """Read validated -> clean -> save processed."""
    with open("params.yaml") as f:
        cfg = yaml.safe_load(f)["cleaning"]

    df = pd.read_parquet(cfg["input_path"])
    out = clean(df, cfg)
    print(f"Rows: {len(df)} -> {len(out)} (dropped {len(df) - len(out)})")
    print(f"Failure rate: {out['is_failed'].mean():.1%}")

    Path(cfg["output_path"]).parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(cfg["output_path"], index=False)
    print(f"Saved -> {cfg['output_path']}")


if __name__ == "__main__":
    main()
