# Agent: retrieval + reranker + LangGraph + Gemini. Separate from the API image: PyTorch and LightGBM
# must not share a process (OpenMP), and only reports need these heavy libraries.
FROM --platform=linux/amd64 python:3.11-slim

COPY --from=public.ecr.aws/awsguru/aws-lambda-adapter:0.9.1 /lambda-adapter /opt/extensions/lambda-adapter

WORKDIR /app
COPY requirements.lock docker/worker.requirements.txt ./
# Compile every package to bytecode now, so no cold start has to do it (uv skips this by default)
ENV UV_COMPILE_BYTECODE=1
RUN pip install --no-cache-dir uv==0.13.10 \
    && uv pip install --system --no-cache --torch-backend cpu -r worker.requirements.txt -c requirements.lock

# The two search models are baked in: fixed versions, no download at startup, no network needed.
# Their names come from params.yaml, so the image and the code can't disagree.
ENV HF_HOME=/opt/hf
COPY params.yaml ./
RUN python -c "import yaml; from sentence_transformers import SentenceTransformer, CrossEncoder; \
r = yaml.safe_load(open('params.yaml'))['retrieval']; \
SentenceTransformer(r['model_name']); CrossEncoder(r['reranker_model'])"

COPY src/agent ./src/agent
COPY src/serving/schemas.py src/serving/jobs.py src/serving/artifacts.py src/serving/secrets.py ./src/serving/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HUB_OFFLINE=1 \
    PORT=8080 \
    AWS_LWA_READINESS_CHECK_PATH=/health \
    AWS_LWA_ASYNC_INIT=true \
    AWS_LWA_PASS_THROUGH_PATH=/events
USER 1000:1000
EXPOSE 8080
CMD ["uvicorn", "src.agent.service:app", "--host", "0.0.0.0", "--port", "8080"]
