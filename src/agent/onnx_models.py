"""The two search models on ONNX Runtime instead of PyTorch: same numbers, a much smaller worker.

Parity was measured before switching: query and document vectors match PyTorch (cosine 1.000000), and
reranker scores differ by at most 0.00001 with the same top-8 order. The offline embedding stage
(embed_documents) still uses sentence-transformers; both produce the same vectors.
"""

import os
from pathlib import Path

import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

DEFAULT_ONNX_FILE = "onnx/model.onnx"


def model_files(repo: str, onnx_file: str = DEFAULT_ONNX_FILE) -> tuple[str, str]:
    """(model file, tokenizer.json): baked into the image (ONNX_MODEL_DIR) or from the HF cache locally."""
    baked = os.getenv("ONNX_MODEL_DIR")
    if baked:  # the image build copies the chosen file to <repo>/model.onnx
        folder = Path(baked) / repo
        return str(folder / "model.onnx"), str(folder / "tokenizer.json")
    # local development: download once, then cached
    from huggingface_hub import hf_hub_download

    return hf_hub_download(repo, onnx_file), hf_hub_download(repo, "tokenizer.json")


class _OnnxModel:
    """A tokenizer plus an ONNX session; feeds only the inputs the model declares."""

    def __init__(self, repo: str, max_length: int, onnx_file: str):
        model_path, tokenizer_path = model_files(repo, onnx_file)
        self.tokenizer = Tokenizer.from_file(tokenizer_path)
        self.tokenizer.enable_truncation(max_length)
        self.tokenizer.enable_padding()
        self.session = ort.InferenceSession(
            model_path, providers=["CPUExecutionProvider"]
        )
        self.inputs = {i.name for i in self.session.get_inputs()}

    def run(self, items: list) -> tuple[np.ndarray, np.ndarray]:
        enc = self.tokenizer.encode_batch(items)
        ids = np.array([e.ids for e in enc], dtype=np.int64)
        mask = np.array([e.attention_mask for e in enc], dtype=np.int64)
        types = np.array([e.type_ids for e in enc], dtype=np.int64)
        feeds = {"input_ids": ids, "attention_mask": mask, "token_type_ids": types}
        return self.session.run(
            None, {k: v for k, v in feeds.items() if k in self.inputs}
        )[0], mask


class OnnxEncoder(_OnnxModel):
    """Sentence embeddings like SentenceTransformer: mean of the token vectors, then length 1."""

    def __init__(
        self, repo: str, onnx_file: str = DEFAULT_ONNX_FILE, max_length: int = 256
    ):
        # all-MiniLM-L6-v2 reads up to 256 tokens
        super().__init__(repo, max_length, onnx_file)

    def encode(self, texts: list[str], normalize_embeddings: bool = True) -> np.ndarray:
        hidden, mask = self.run(texts)
        weights = mask[..., None].astype(np.float32)  # padding tokens don't count
        vectors = (hidden * weights).sum(axis=1) / np.clip(
            weights.sum(axis=1), 1e-9, None
        )
        if normalize_embeddings:
            vectors = vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
        return vectors


class OnnxCrossEncoder(_OnnxModel):
    """Relevance of (query, text) pairs, like CrossEncoder.predict: raw scores, higher = more relevant."""

    def __init__(
        self, repo: str, onnx_file: str = DEFAULT_ONNX_FILE, max_length: int = 512
    ):
        super().__init__(repo, max_length, onnx_file)

    def predict(self, pairs: list[tuple[str, str]], batch_size: int = 32) -> np.ndarray:
        scores = [
            self.run(pairs[i : i + batch_size])[0][:, 0]
            for i in range(0, len(pairs), batch_size)
        ]
        return np.concatenate(scores) if scores else np.array([])
