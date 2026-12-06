"""Publish the exported champion to S3 with its lineage, for the cloud API to load (MODEL_S3_URI).

python -m src.serving.publish      # after `dvc repro export`, with all changes committed
"""

import json
import sys
from pathlib import Path

import yaml

from src.serving.artifacts import LINEAGE_FILE, build_lineage, dvc_hash, git_sha


def published_prefix(prefix: str, lineage: dict) -> str:
    """One folder per (risk model, duration model, code) combination: never overwritten."""
    risk, duration = (
        lineage["risk_model"]["version"],
        lineage["duration_model"]["version"],
    )
    return f"{prefix}/risk-v{risk}_duration-v{duration}_{lineage['git_sha']}/"


def publish(model_dir: Path, bucket: str, prefix: str, lineage: dict, s3) -> str:
    """Upload the model files plus lineage.json; returns the S3 folder to use as MODEL_S3_URI."""
    folder = published_prefix(prefix, lineage)
    for path in sorted(model_dir.glob("*")):
        if path.suffix in (".txt", ".json") and path.name != LINEAGE_FILE:
            s3.upload_file(str(path), bucket, folder + path.name)
    s3.put_object(
        Bucket=bucket, Key=folder + LINEAGE_FILE, Body=json.dumps(lineage, indent=2)
    )
    return f"s3://{bucket}/{folder}"


def publish_agent_data(files: list, bucket: str, prefix: str, version: str, s3) -> str:
    """Upload the worker's data (documents, embeddings, trials) to a folder named after its version."""
    folder = f"{prefix}/docs-{version}/"
    for name in files:
        s3.upload_file(name, bucket, folder + Path(name).name)
    return f"s3://{bucket}/{folder}"


def main() -> None:
    with open("params.yaml") as f:
        cfg = yaml.safe_load(f)["publish"]
    sha = git_sha()
    if sha == "unknown" or sha.endswith(
        "-dirty"
    ):  # the lineage must name a real commit
        sys.exit(f"git state is '{sha}': commit your changes before publishing")
    model_dir = Path(cfg["model_dir"])
    lineage = build_lineage(
        model_dir, sha, dvc_hash(Path("dvc.lock"), cfg["data_artifact"])
    )
    import boto3  # only needed here

    s3 = boto3.client("s3")
    uri = publish(model_dir, cfg["bucket"], cfg["prefix"], lineage, s3)
    docs_version = dvc_hash(Path("dvc.lock"), cfg["agent_files"][0])[
        :12
    ]  # the documents' DVC hash
    agent_uri = publish_agent_data(
        cfg["agent_files"], cfg["bucket"], cfg["agent_prefix"], docs_version, s3
    )
    print(f"Published.\n  MODEL_S3_URI={uri}\n  AGENT_DATA_S3_URI={agent_uri}")


if __name__ == "__main__":
    main()
