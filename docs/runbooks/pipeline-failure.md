# Runbook: Data pipeline failure

**When:** `dvc repro` stops with an error.

1. Read the **last** error line first, then the stage name DVC printed (`Running stage '...'`).
2. Common causes:
   | Symptom | Cause | Fix |
   |---|---|---|
   | HTTP 429 / 5xx in `ingest` | ClinicalTrials.gov rate limit or outage | Wait, then `dvc repro` again |
   | `SchemaError` from pandera in `validate` | The API changed a field | Inspect `data/quarantine/`, update the schema and flattening code, add a test |
   | Many rows quarantined | Data quality drop | Do not retrain; investigate the bad rows |
   | `No module named 'src'` | Command not run from the project root | `cd` to the root; use `python -m src....` |
   | Segmentation fault | LightGBM and PyTorch in one process (OpenMP) | Keep them in separate processes (ADR-0016) |
3. Re-run with `dvc repro`: finished stages are skipped, so only the failed stage and the ones after it run.
4. Do not promote or export a model until the pipeline is green.

**After deployment (Block 7):** a scheduled run reports failures by alert; the steps above stay the same.
