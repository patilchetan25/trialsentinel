"""Download phase 2-3 interventional trials from the ClinicalTrials.gov API v2."""

import time
from pathlib import Path  # put this under "import time" (standard library imports)

import pandas as pd  # put this with requests and yaml (third-party imports)
import requests
import yaml


def load_config(path: str = "params.yaml") -> dict:
    """Read params.yaml and return only the ingestion settings."""
    with open(path) as f:  # "with" closes the file automatically
        return yaml.safe_load(f)["ingestion"]


def build_query(cfg: dict) -> dict:
    """Turn our config into the API's query parameters."""
    # ["PHASE2", "PHASE3"] -> "AREA[Phase]PHASE2 OR AREA[Phase]PHASE3"
    phase_filter = " OR ".join(f"AREA[Phase]{p}" for p in cfg["phases"])
    return {
        "pageSize": cfg["page_size"],
        "filter.advanced": f"AREA[StudyType]{cfg['study_type']} AND ({phase_filter})",
        "filter.overallStatus": ",".join(
            cfg["statuses"]
        ),  # "COMPLETED,TERMINATED,WITHDRAWN"
    }


def fetch_page(cfg: dict, params: dict, page_token: str | None = None) -> dict:
    """Fetch one page of studies. Retry with exponential backoff on failure."""
    if page_token:
        params = {
            **params,
            "pageToken": page_token,
        }  # copy; don't change the caller's dict

    for attempt in range(1, cfg["max_retries"] + 1):
        try:
            response = requests.get(
                cfg["base_url"], params=params, timeout=cfg["timeout_seconds"]
            )
            response.raise_for_status()  # turn HTTP errors (4xx/5xx) into exceptions
            return response.json()  # JSON text -> Python dict
        except requests.RequestException as err:
            if attempt == cfg["max_retries"]:
                raise  # out of retries: let the error go up
            wait = 2**attempt  # 2s, then 4s (no wait after the last try)
            print(f"Attempt {attempt} failed ({err}). Retrying in {wait}s...")
            time.sleep(wait)


def fetch_all(cfg: dict) -> list[dict]:
    """Download all pages (or up to max_pages) and return one list of studies."""
    params = build_query(cfg)
    studies: list[dict] = []
    page_token = None
    page = 0

    while True:
        data = fetch_page(cfg, params, page_token)
        studies.extend(data.get("studies", []))  # add this page's trials to our list
        page += 1
        print(f"Page {page}: {len(studies)} studies so far")

        page_token = data.get("nextPageToken")
        if not page_token:  # no token = this was the last page
            break
        if cfg["max_pages"] and page >= cfg["max_pages"]:  # stop early on test runs
            break
        time.sleep(0.2)  # short pause: be polite to the API

    return studies


def dig(data: dict, *keys, default=None):
    """Walk a nested dict safely. dig(d, "a", "b") returns d["a"]["b"] or default."""
    for key in keys:
        if not isinstance(data, dict) or key not in data:
            return default  # missing field: no crash, return default
        data = data[key]
    return data


def flatten_study(study: dict) -> dict:
    """Turn one nested study into one flat row. Raw layer: keep everything we may need."""
    p = study.get("protocolSection", {})
    status, design = p.get("statusModule", {}), p.get("designModule", {})
    interventions = dig(p, "armsInterventionsModule", "interventions", default=[])
    locations = dig(p, "contactsLocationsModule", "locations", default=[])
    return {
        "nct_id": dig(p, "identificationModule", "nctId"),
        "overall_status": status.get("overallStatus"),  # label source
        "start_date": dig(status, "startDateStruct", "date"),
        "primary_completion_date": dig(
            status, "primaryCompletionDateStruct", "date"
        ),  # label only
        "why_stopped": status.get("whyStopped"),  # analysis only
        "phases": design.get("phases", []),
        "sponsor_class": dig(p, "sponsorCollaboratorsModule", "leadSponsor", "class"),
        "conditions": dig(p, "conditionsModule", "conditions", default=[]),
        "intervention_types": sorted(
            {i["type"] for i in interventions if i.get("type")}
        ),
        "allocation": dig(design, "designInfo", "allocation"),
        "masking": dig(design, "designInfo", "maskingInfo", "masking"),
        "primary_purpose": dig(design, "designInfo", "primaryPurpose"),
        "enrollment_count": dig(design, "enrollmentInfo", "count"),
        "enrollment_type": dig(design, "enrollmentInfo", "type"),  # ACTUAL = leakage!
        "num_sites": len(locations),
        "countries": sorted(
            {loc["country"] for loc in locations if loc.get("country")}
        ),
        "sex": dig(p, "eligibilityModule", "sex"),
        "min_age": dig(p, "eligibilityModule", "minimumAge"),
        "max_age": dig(p, "eligibilityModule", "maximumAge"),
        "healthy_volunteers": dig(p, "eligibilityModule", "healthyVolunteers"),
    }


def save_parquet(rows: list[dict], path: str) -> None:
    """Save rows as Parquet, with an ingestion timestamp in UTC."""
    df = pd.DataFrame(rows)  # list of dicts -> table
    df["ingested_at"] = pd.Timestamp.now(tz="UTC")  # when we downloaded it
    Path(path).parent.mkdir(parents=True, exist_ok=True)  # create data/raw/ if missing
    df.to_parquet(path, index=False)  # index=False: no extra 0,1,2 column
    print(f"Saved {len(df)} rows x {df.shape[1]} columns -> {path}")


def main() -> None:
    """Config -> download -> flatten -> save."""
    cfg = load_config()
    studies = fetch_all(cfg)
    rows = [flatten_study(s) for s in studies]  # one flat row per trial
    save_parquet(rows, cfg["output_path"])


if __name__ == "__main__":
    main()
