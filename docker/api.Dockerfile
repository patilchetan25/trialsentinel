# Risk API: FastAPI + LightGBM. The same image runs locally (docker run) and on AWS Lambda.
# linux/amd64 on purpose: it installs from requirements.lock, the exact versions CI tests.
FROM --platform=linux/amd64 python:3.11-slim

# Lambda Web Adapter: turns Lambda events into normal HTTP requests for uvicorn (ignored outside Lambda)
COPY --from=public.ecr.aws/awsguru/aws-lambda-adapter:0.9.1 /lambda-adapter /opt/extensions/lambda-adapter

# LightGBM needs the OpenMP runtime on Linux
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.lock docker/api.requirements.txt ./
# Compile every package to bytecode now, so no cold start has to do it (uv skips this by default)
ENV UV_COMPILE_BYTECODE=1
RUN pip install --no-cache-dir uv==0.13.10 \
    && uv pip install --system --no-cache -r api.requirements.txt -c requirements.lock

COPY src/serving ./src/serving

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    AWS_LWA_READINESS_CHECK_PATH=/health \
    AWS_LWA_ASYNC_INIT=true \
    MODEL_CACHE_DIR=/tmp/models
USER 1000:1000
EXPOSE 8080
CMD ["uvicorn", "src.serving.app:app", "--host", "0.0.0.0", "--port", "8080"]
