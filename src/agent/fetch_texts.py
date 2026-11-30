"""Download each trial's text (title, summary, keywords, drug names) for the RAG agent."""

from pathlib import Path

import pandas as pd
import yaml

from src.ingestion.fetch_trials import build_query, dig, fetch_page


def parse_text(study: dict) -> dict:
    """One API study -> one row of text fields."""
    p = study.get("protocolSection", {})
    interventions = dig(p, "armsInterventionsModule", "interventions", default=[])
    return {
        "nct_id": dig(p, "identificationModule", "nctId"),
        "brief_title": dig(p, "identificationModule", "briefTitle"),
        "brief_summary": dig(p, "descriptionModule", "briefSummary"),
        "keywords": dig(p, "conditionsModule", "keywords", default=[]),
        "intervention_names": [i["name"] for i in interventions if i.get("name")],
    }


def fetch_texts(ingest_cfg: dict, fields: str, max_pages: int | None) -> pd.DataFrame:
    """Page through the API asking ONLY for text fields (smaller, faster responses)."""
    params = build_query(ingest_cfg) | {"fields": fields}  # same trials as ingestion
    rows, token, page = [], None, 0
    while True:
        data = fetch_page(ingest_cfg, params, token)  # reuses timeout + retries
        rows.extend(parse_text(s) for s in data.get("studies", []))
        page += 1
        token = data.get("nextPageToken")
        if not token or (max_pages and page >= max_pages):
            return pd.DataFrame(rows)


def main() -> None:
    """Download the text of every trial in our population and save it as Parquet."""
    with open("params.yaml") as f:
        params = yaml.safe_load(f)
    cfg = params["texts"]

    texts = fetch_texts(params["ingestion"], cfg["fields"], cfg["max_pages"])
    texts = texts.drop_duplicates("nct_id")  # safety: one row per trial
    Path(cfg["output_path"]).parent.mkdir(parents=True, exist_ok=True)
    texts.to_parquet(cfg["output_path"], index=False)
    print(f"Saved {len(texts)} trial texts -> {cfg['output_path']}")


if __name__ == "__main__":
    main()
