# ADR-0013: Deploy without Docker

**Status:** Superseded by ADR-0014 (2026-11-28). Kept for history.

**Context.** The project owner decided not to use Docker for deployment (no Dockerfiles, no images we
build, no ECR/ECS). The earlier design used Lambda container images, because the full Python stack is too
big for a Lambda zip:

| Package set | Size (unzipped) |
|---|---|
| Whole training environment (`.venv`) | ~792 MB |
| pyarrow / scipy / pandas / mlflow | 127 / 83 / 54 / 66 MB |
| **Serving needs only: numpy + lightgbm** | **~32 MB** |
| Lambda zip limit (function + layers, unzipped) | 250 MB |

**Decision.**
1. **Serving = Lambda zip package**, not an image: FastAPI + Mangum + numpy + lightgbm. The champion is
   exported as LightGBM's text model (~330 KB) plus a small JSON (feature order + categories). No pandas,
   scikit-learn or MLflow at runtime. Tested: numpy-only predictions match the pandas pipeline exactly
   (max difference 0.0).
2. **Explanations without the `shap` library at runtime:** LightGBM's built-in
   `predict(..., pred_contrib=True)` returns exact SHAP values (one column per feature + a bias column).
3. **Heavy jobs (data pipeline, training) run on AWS-managed environments**, never on images we build:
   SageMaker Processing / Training jobs with AWS's prebuilt framework environments (script mode +
   `requirements.txt`), or locally. "No Docker" means we never write or build a Dockerfile.
4. **Small glue Lambdas** (e.g. `promote_fn`) stay zip packages with only boto3.
5. **Dashboard:** Streamlit Community Cloud (connects to the GitHub repo), not ECS.
6. **Local development:** run FastAPI with `uvicorn`; no Docker Compose.

**Consequences.**
- Simpler toolchain (no Docker Desktop, no ECR), smaller and faster-starting Lambda packages.
- An export step is needed: champion → `model.txt` + `model_meta.json`. Serving code must rebuild inputs
  exactly like training (feature order, category codes); a parity test guards this.
- Known gotcha: LightGBM on Linux needs the OpenMP library `libgomp.so.1`. If the Lambda runtime lacks it,
  we ship it inside the zip's `lib/` folder (Lambda adds it to the library path).
- The managed SageMaker environments limit which package versions are available; pinned versions must
  match what we test locally.
