"""Download phase 2-3 interventional trials from the ClinicalTrials.gov API v2."""
import time

import requests
import yaml


def load_config(path: str = "params.yaml") -> dict:
    """Read params.yaml and return only the ingestion settings."""
    with open(path) as f:                 # "with" closes the file automatically
        return yaml.safe_load(f)["ingestion"]

def build_query(cfg: dict) -> dict:
    """Turn our config into the API's query parameters."""
    # ["PHASE2", "PHASE3"] -> "AREA[Phase]PHASE2 OR AREA[Phase]PHASE3"
    phase_filter = " OR ".join(f"AREA[Phase]{p}" for p in cfg["phases"])
    return {
        "pageSize": cfg["page_size"],
        "filter.advanced": f"AREA[StudyType]{cfg['study_type']} AND ({phase_filter})",
        "filter.overallStatus": ",".join(cfg["statuses"]),  # "COMPLETED,TERMINATED,WITHDRAWN"
    }

def fetch_page(cfg: dict, params: dict, page_token: str | None = None) -> dict:
    """Fetch one page of studies. Retry with exponential backoff on failure."""
    if page_token:
        params = {**params, "pageToken": page_token}  # copy; don't change the caller's dict

    for attempt in range(1, cfg["max_retries"] + 1):
        try:
            response = requests.get(
                cfg["base_url"], params=params, timeout=cfg["timeout_seconds"]
            )
            response.raise_for_status()  # turn HTTP errors (4xx/5xx) into exceptions
            return response.json()       # JSON text -> Python dict
        except requests.RequestException as err:
            if attempt == cfg["max_retries"]:
                raise                    # out of retries: let the error go up
            wait = 2 ** attempt          # 2, 4, 8 seconds
            print(f"Attempt {attempt} failed ({err}). Retrying in {wait}s...")
            time.sleep(wait)