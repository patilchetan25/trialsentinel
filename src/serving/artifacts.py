"""Where the served model comes from (local folder or S3), and its lineage: which code and data made it.

Locally the API reads models/serving/. On AWS, MODEL_S3_URI points to a published folder in S3, which is
downloaded once at startup. Every response then carries the lineage, so any number can be traced back.
"""

import json
import os
import subprocess
from functools import partial
from pathlib import Path

import yaml

LINEAGE_FILE = "lineage.json"


def split_s3_uri(uri: str) -> tuple[str, str]:
    """'s3://bucket/a/b/' -> ('bucket', 'a/b/')."""
    bucket, _, prefix = uri.removeprefix("s3://").partition("/")
    return bucket, prefix.rstrip("/") + "/"


def download_prefix(uri: str, dest: Path, s3) -> Path:
    """Copy every file under an S3 folder into dest (one flat folder: our model files)."""
    bucket, prefix = split_s3_uri(uri)
    dest.mkdir(parents=True, exist_ok=True)
    keys = [
        o["Key"]
        for o in s3.list_objects_v2(Bucket=bucket, Prefix=prefix).get("Contents", [])
    ]
    if not keys:
        raise FileNotFoundError(f"no files under {uri}")
    for key in keys:
        s3.download_file(bucket, key, str(dest / Path(key).name))
    return dest


def resolve_model_dir(s3_client_factory=None) -> Path:
    """MODEL_S3_URI set (AWS) -> download to /tmp once; otherwise the local folder (MODEL_DIR)."""
    uri = os.getenv("MODEL_S3_URI")
    if not uri:
        local = Path(os.getenv("MODEL_DIR", "models/serving"))
        if not (local / "model_meta.json").exists():
            raise FileNotFoundError(
                f"no model in {local}: set MODEL_S3_URI to a published folder, or run `dvc repro export`"
            )
        return local
    if s3_client_factory is None:
        import boto3  # only needed on AWS

        s3_client_factory = partial(boto3.client, "s3")
    dest = Path(
        os.getenv("MODEL_CACHE_DIR", "/tmp/models")
    )  # /tmp is Lambda's writable disk
    return download_prefix(uri, dest, s3_client_factory())


def dvc_hash(lock_path: Path, artifact: str) -> str | None:
    """The md5 that DVC recorded for an output in dvc.lock: the exact version of that file."""
    lock = yaml.safe_load(lock_path.read_text())
    for stage in lock.get("stages", {}).values():
        for out in stage.get("outs", []):
            if out["path"] == artifact:
                return out["md5"]
    return None


def git_sha() -> str:
    """The current commit (12 characters), with '-dirty' if tracked files have uncommitted changes."""
    try:
        sha = subprocess.run(
            ["git", "rev-parse", "--short=12", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        # exit code 1 = uncommitted changes, so a non-zero code is an answer here, not an error
        diff = subprocess.run(["git", "diff", "--quiet", "HEAD"], check=False)
        dirty = diff.returncode != 0
    except (OSError, subprocess.CalledProcessError):  # no git (e.g. inside an image)
        return "unknown"
    return sha + ("-dirty" if dirty else "")


def build_lineage(model_dir: Path, sha: str, data_version: str | None) -> dict:
    """Which code, data and registered models produced the files in model_dir."""
    risk = json.loads((model_dir / "model_meta.json").read_text())
    duration = json.loads((model_dir / "duration_meta.json").read_text())
    return {
        "git_sha": sha,
        "data_version": data_version or "unknown",
        "risk_model": {"version": str(risk["model_version"]), "run_id": risk["run_id"]},
        "duration_model": {
            "version": str(duration["model_version"]),
            "run_id": duration["run_id"],
        },
    }


def load_lineage(
    model_dir: Path, data_artifact: str = "data/features/features.parquet"
) -> dict:
    """Published folders carry lineage.json; a local folder gets it computed from git and dvc.lock."""
    published = model_dir / LINEAGE_FILE
    if published.exists():
        return json.loads(published.read_text())
    lock = Path("dvc.lock")
    data_version = dvc_hash(lock, data_artifact) if lock.exists() else None
    return build_lineage(model_dir, git_sha(), data_version)
