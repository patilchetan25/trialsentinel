"""Validate raw trials: keep good rows, quarantine bad rows, stop if too many fail."""

from pathlib import Path

import pandas as pd
import pandera.pandas as pa
import yaml

from src.validation.schema import raw_schema


def split_valid_invalid(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (good_rows, bad_rows). Bad rows get a 'failed_checks' column."""
    try:
        raw_schema.validate(df, lazy=True)
        return df, df.iloc[0:0]  # all good: return an empty "bad" table
    except pa.errors.SchemaErrors as err:
        failures = err.failure_cases  # one row per failed check
        if failures["index"].isna().any():
            raise  # dataset-level failure (e.g. missing column): stop now
        # Group by row number and join all failed checks for that row into one text
        reasons = failures.groupby("index")["check"].agg(
            lambda checks: "; ".join(map(str, checks))
        )
        bad = df.loc[reasons.index].copy()
        bad["failed_checks"] = reasons
        return df.drop(index=reasons.index), bad


def main() -> None:
    """Read raw -> split -> save quarantine -> stop if too many bad -> save good."""
    with open("params.yaml") as f:
        cfg = yaml.safe_load(f)["validation"]

    df = pd.read_parquet(cfg["input_path"])
    good, bad = split_valid_invalid(df)
    bad_fraction = len(bad) / len(df)
    print(f"Valid: {len(good)} | Quarantined: {len(bad)} ({bad_fraction:.2%})")

    Path(cfg["quarantine_path"]).parent.mkdir(parents=True, exist_ok=True)
    bad.to_parquet(cfg["quarantine_path"], index=False)  # always save, for review

    if bad_fraction > cfg["max_bad_fraction"]:
        raise ValueError(
            f"{bad_fraction:.2%} of rows failed (limit {cfg['max_bad_fraction']:.0%})"
        )

    Path(cfg["output_path"]).parent.mkdir(parents=True, exist_ok=True)
    good.to_parquet(cfg["output_path"], index=False)
    print(f"Saved valid rows -> {cfg['output_path']}")


if __name__ == "__main__":
    main()
