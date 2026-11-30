"""Build one search document per trial: searchable text + metadata (for filtering and citing)."""

from pathlib import Path

import pandas as pd
import yaml

META_COLUMNS = [
    "nct_id",
    "start_date",
    "overall_status",
    "why_stopped",
    "phase",
    "sponsor_class",
]


def as_list(value) -> list:
    """Parquet gives arrays (or None); turn them into plain lists."""
    return [] if value is None else list(value)


def document_text(row: pd.Series) -> str:
    """Title, summary, conditions, drug names, keywords. NOT the outcome (that stays metadata)."""
    parts = [
        row["brief_title"] or "",
        row["brief_summary"] or "",
        "Conditions: " + ", ".join(as_list(row["conditions"])),
        "Interventions: " + ", ".join(as_list(row["intervention_names"])),
        "Keywords: " + ", ".join(as_list(row["keywords"])),
    ]
    return "\n".join(p for p in parts if p.strip())  # skip empty parts


def main() -> None:
    """Join trial texts with cleaned trial facts; save one document per trial."""
    with open("params.yaml") as f:
        cfg = yaml.safe_load(f)["documents"]

    texts = pd.read_parquet(cfg["texts_path"])
    clean = pd.read_parquet(cfg["clean_path"])
    docs = clean[META_COLUMNS + ["conditions"]].merge(
        texts, on="nct_id", how="inner", validate="one_to_one"
    )
    docs["text"] = docs.apply(document_text, axis=1)

    Path(cfg["output_path"]).parent.mkdir(parents=True, exist_ok=True)
    docs[META_COLUMNS + ["text"]].to_parquet(cfg["output_path"], index=False)
    print(f"Saved {len(docs)} documents -> {cfg['output_path']}")


if __name__ == "__main__":
    main()
