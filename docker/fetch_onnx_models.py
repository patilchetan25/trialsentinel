"""Image build step: copy the two search models (ONNX file + tokenizer) into ONNX_MODEL_DIR.

The model names come from params.yaml, so the image and the code always use the same models.
"""

import os
import shutil
from pathlib import Path

import yaml
from huggingface_hub import hf_hub_download

with open("params.yaml") as f:
    retrieval = yaml.safe_load(f)["retrieval"]

target = Path(os.environ["ONNX_MODEL_DIR"])
for repo in (retrieval["model_name"], retrieval["reranker_model"]):
    folder = target / repo
    folder.mkdir(parents=True, exist_ok=True)
    shutil.copy(
        hf_hub_download(repo, retrieval["onnx_file"]), folder / "model.onnx"
    )  # the chosen variant
    shutil.copy(hf_hub_download(repo, "tokenizer.json"), folder / "tokenizer.json")
    print(f"{repo}: {(folder / 'model.onnx').stat().st_size / 1e6:.0f} MB")
