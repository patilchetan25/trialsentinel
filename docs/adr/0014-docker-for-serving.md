# ADR-0014: Use Docker for the serving API (supersedes ADR-0013)

**Status:** Accepted (deployment in progress). Extended by ADR-0021: the report worker and the training job also run as container images (Lambda and Fargate).

**Context.** ADR-0013 chose no Docker and a slim Lambda zip. Re-evaluated against the project goal (an
MLOps / ML engineering role, where containers are a standard skill) and two technical pains of the zip
approach: Lambda's 250 MB unzipped limit and LightGBM's Linux OpenMP library (`libgomp.so.1`), which must
be shipped by hand in a zip.

**Decision.** Use Docker with a **small scope**:
1. **One `Dockerfile` for the FastAPI service.** The same image runs locally (`docker run`) and on AWS
   Lambda as a container image (pushed to ECR, behind API Gateway). `libgomp` is installed in the image.
2. **Keep the slim model export** from ADR-0013: champion → LightGBM text model + JSON (feature order +
   categories); runtime needs only numpy + lightgbm + FastAPI. Small image, fast cold starts.
3. **SHAP at runtime via LightGBM `pred_contrib`** (no `shap` library in the image).
4. **Not containerized:** the data pipeline and training (local, or AWS-managed SageMaker environments),
   and the dashboard (Streamlit Community Cloud).

**Consequences.**
- Resume-relevant skill; identical environment on laptop, CI and AWS; no zip-size or native-library tricks.
- New tools: Docker Desktop locally, ECR on AWS (storage cost: cents per month).
- CI builds and pushes one image; Lambda images can be up to 10 GB, but ours should stay small (target
  under ~300 MB) thanks to the slim export.
