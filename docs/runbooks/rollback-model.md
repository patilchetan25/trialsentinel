# Runbook: Roll back the model

**When:** a newly promoted model behaves badly (prediction distribution jumps, complaints, errors after a promotion).

**As built (local: MLflow registry + exported files):**
1. Find the previous good version: open the MLflow UI
   (`mlflow ui --backend-store-uri sqlite:///mlflow.db --port 5001`) → Models → `trialsentinel-risk`,
   or in Python (tracking URI `sqlite:///mlflow.db`):
   `MlflowClient().search_model_versions("name='trialsentinel-risk'")`.
2. Move the alias back: `MlflowClient().set_registered_model_alias("trialsentinel-risk", "champion", "<good_version>")`
   (in the UI: the version page → Aliases → `champion`).
3. Re-export the champion for serving: `dvc repro --force --single-item export`.
4. Restart the risk API (`uvicorn src.serving.app:app --port 8000`).
5. Verify: `curl localhost:8000/health` shows `model_version` = the good version.
6. Write a short note on what went wrong and which check should have caught it.

**After deployment (Block 7):** the same steps, with the champion read by the deployed service; see the
deployment ADRs.
