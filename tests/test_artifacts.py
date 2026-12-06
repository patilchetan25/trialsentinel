"""Model loading from S3 and lineage, with a fake S3 client (no AWS, no network)."""

import json
from pathlib import Path

import pytest

from src.serving.artifacts import (
    LINEAGE_FILE,
    build_lineage,
    download_prefix,
    dvc_hash,
    load_lineage,
    resolve_model_dir,
    split_s3_uri,
)
from src.serving.publish import publish


class FakeS3:
    """Keeps 'uploaded' objects in a dict; serves list and download from it."""

    def __init__(self, objects=None):
        self.objects = dict(objects or {})

    def list_objects_v2(self, Bucket, Prefix):
        keys = [k for (b, k) in self.objects if b == Bucket and k.startswith(Prefix)]
        return {"Contents": [{"Key": k} for k in keys]} if keys else {}

    def download_file(self, bucket, key, filename):
        Path(filename).write_bytes(self.objects[(bucket, key)])

    def upload_file(self, filename, bucket, key):
        self.objects[(bucket, key)] = Path(filename).read_bytes()

    def put_object(self, Bucket, Key, Body):
        self.objects[(Bucket, Key)] = Body.encode()


def model_folder(tmp_path):
    folder = tmp_path / "serving"
    folder.mkdir(parents=True)
    (folder / "model.txt").write_text("tree")
    (folder / "model_meta.json").write_text(
        json.dumps({"model_version": 5, "run_id": "r1"})
    )
    (folder / "duration_meta.json").write_text(
        json.dumps({"model_version": 1, "run_id": "r2"})
    )
    return folder


def test_split_s3_uri():
    assert split_s3_uri("s3://bucket/a/b") == ("bucket", "a/b/")


def test_publish_then_download_round_trip(tmp_path):
    s3 = FakeS3()
    lineage = build_lineage(model_folder(tmp_path), "abc123def456", "md5x")
    uri = publish(model_folder(tmp_path / "x"), "bkt", "serving", lineage, s3)
    assert uri == "s3://bkt/serving/risk-v5_duration-v1_abc123def456/"
    dest = download_prefix(uri, tmp_path / "downloaded", s3)
    assert (dest / "model.txt").read_text() == "tree"
    assert load_lineage(dest)["data_version"] == "md5x"  # published lineage.json wins


def test_model_dir_comes_from_s3_only_when_configured(tmp_path, monkeypatch):
    monkeypatch.delenv("MODEL_S3_URI", raising=False)
    local = model_folder(tmp_path / "local")
    monkeypatch.setenv("MODEL_DIR", str(local))
    assert resolve_model_dir() == local  # local default: no S3 call
    monkeypatch.setenv("MODEL_DIR", str(tmp_path / "empty"))
    with pytest.raises(FileNotFoundError, match="set MODEL_S3_URI"):
        resolve_model_dir()  # neither S3 nor a local model: a clear message, not a crash later
    s3 = FakeS3({("bkt", "serving/v1/model.txt"): b"tree"})
    monkeypatch.setenv("MODEL_S3_URI", "s3://bkt/serving/v1/")
    monkeypatch.setenv("MODEL_CACHE_DIR", str(tmp_path / "cache"))
    assert (resolve_model_dir(lambda: s3) / "model.txt").read_bytes() == b"tree"


def test_empty_s3_folder_fails_loudly(tmp_path):
    with pytest.raises(FileNotFoundError, match="no files under"):
        download_prefix("s3://bkt/missing/", tmp_path, FakeS3())


def test_data_version_is_the_dvc_hash(tmp_path):
    lock = tmp_path / "dvc.lock"
    lock.write_text(
        "schema: '2.0'\nstages:\n  features:\n    outs:\n"
        "    - path: data/features/features.parquet\n      hash: md5\n      md5: c976\n"
    )
    assert dvc_hash(lock, "data/features/features.parquet") == "c976"
    assert dvc_hash(lock, "other.parquet") is None


def test_lineage_file_is_not_uploaded_twice(tmp_path):
    folder = model_folder(tmp_path)
    (folder / LINEAGE_FILE).write_text(
        "{}"
    )  # an old local copy must not overwrite the new one
    s3 = FakeS3()
    lineage = build_lineage(folder, "abc", None)
    publish(folder, "bkt", "serving", lineage, s3)
    assert (
        json.loads(s3.objects[("bkt", "serving/risk-v5_duration-v1_abc/lineage.json")])[
            "git_sha"
        ]
        == "abc"
    )


def test_agent_data_is_published_to_a_versioned_folder(tmp_path):
    from src.serving.publish import publish_agent_data

    files = []
    for name in ["documents.parquet", "embeddings.npz"]:
        (tmp_path / name).write_text(name)
        files.append(str(tmp_path / name))
    s3 = FakeS3()
    uri = publish_agent_data(files, "bkt", "agent", "abc123", s3)
    assert uri == "s3://bkt/agent/docs-abc123/"
    assert sorted(k for _, k in s3.objects) == [
        "agent/docs-abc123/documents.parquet",
        "agent/docs-abc123/embeddings.npz",
    ]
