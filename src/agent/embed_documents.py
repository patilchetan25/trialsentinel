"""Embed every search document once (offline). Saves vectors + trial IDs together."""

from pathlib import Path

import numpy as np
import pandas as pd
import yaml
from sentence_transformers import SentenceTransformer


def main() -> None:
    """Turn each document's text into a normalized 384-number vector."""
    with open("params.yaml") as f:
        cfg = yaml.safe_load(f)["embeddings"]

    docs = pd.read_parquet(cfg["documents_path"])
    model = SentenceTransformer(cfg["model_name"])  # picks GPU (mps/cuda) or CPU itself
    vectors = model.encode(
        docs["text"].tolist(),
        batch_size=cfg["batch_size"],
        normalize_embeddings=True,  # length 1, so cosine similarity = dot product
        show_progress_bar=True,
    )
    Path(cfg["output_path"]).parent.mkdir(parents=True, exist_ok=True)
    np.savez(
        cfg["output_path"], ids=docs["nct_id"].to_numpy(dtype=str), vectors=vectors
    )
    print(
        f"Saved {vectors.shape[0]} vectors of size {vectors.shape[1]} -> {cfg['output_path']}"
    )


if __name__ == "__main__":
    main()
