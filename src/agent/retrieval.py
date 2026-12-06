"""Search past trials: keyword search (BM25), meaning search (embeddings), merged with RRF."""

import re

import numpy as np
import pandas as pd
from rank_bm25 import BM25Okapi

from src.agent.onnx_models import DEFAULT_ONNX_FILE, OnnxEncoder


def tokenize(text: str) -> list[str]:
    """Lowercase words and numbers: 'Lacosamide (LCM)' -> ['lacosamide', 'lcm']."""
    return re.findall(r"[a-z0-9]+", text.lower())


def allowed_mask(docs: pd.DataFrame, before, exclude_id: str | None) -> np.ndarray:
    """Leakage filter: only trials that started BEFORE the query trial, never the trial itself."""
    allowed = (docs["start_date"] < pd.Timestamp(before)).to_numpy()
    if exclude_id is not None:
        allowed = (
            allowed & (docs["nct_id"] != exclude_id).to_numpy()
        )  # new array (pandas 3)
    return allowed


class KeywordIndex:
    """BM25 over every document's text. Built once, then searched many times."""

    def __init__(self, docs: pd.DataFrame):
        self.docs = docs
        self.bm25 = BM25Okapi([tokenize(t) for t in docs["text"]])

    def scores(self, query: str, allowed: np.ndarray) -> np.ndarray:
        """BM25 score for every document; not-allowed documents get -inf (never chosen)."""
        return np.where(allowed, self.bm25.get_scores(tokenize(query)), -np.inf)


class VectorIndex:
    """Meaning search: one normalized vector per document; similarity = dot product."""

    def __init__(
        self, docs: pd.DataFrame, vectors_path: str, model_name: str, onnx_file: str
    ):
        saved = np.load(vectors_path)
        if not np.array_equal(saved["ids"], docs["nct_id"].to_numpy(dtype=str)):
            raise ValueError(
                "vectors and documents are out of order: re-run embed_documents"
            )
        self.vectors = saved["vectors"]
        self.model = OnnxEncoder(model_name, onnx_file)  # ONNX: same vectors as PyTorch

    def scores(self, query: str, allowed: np.ndarray) -> np.ndarray:
        """Cosine similarity with every document; not-allowed documents get -inf."""
        q = self.model.encode([query], normalize_embeddings=True)[0]
        return np.where(allowed, self.vectors @ q, -np.inf)


def rrf(score_lists: list[np.ndarray], k: int = 60) -> np.ndarray:
    """Reciprocal Rank Fusion: each list gives every document 1 / (k + rank)."""
    fused = np.zeros(len(score_lists[0]))
    for scores in score_lists:
        order = np.argsort(-scores)  # best first
        ranks = np.empty(len(scores))
        ranks[order] = np.arange(1, len(scores) + 1)  # rank 1 = best
        fused += np.where(np.isfinite(scores), 1.0 / (k + ranks), 0.0)
    return fused


class HybridSearch:
    """Keyword + meaning search, merged with RRF, with the leakage filter applied first."""

    def __init__(self, docs: pd.DataFrame, cfg: dict):
        self.docs = docs
        self.rrf_k = cfg["rrf_k"]
        self.keyword = KeywordIndex(docs)
        self.vector = VectorIndex(
            docs,
            cfg["vectors_path"],
            cfg["model_name"],
            cfg.get("onnx_file", DEFAULT_ONNX_FILE),
        )

    def search(self, query: str, before, exclude_id: str | None = None, k: int = 10):
        """Top-k similar past trials (started before `before`), best first."""
        allowed = allowed_mask(self.docs, before, exclude_id)
        fused = rrf(
            [self.keyword.scores(query, allowed), self.vector.scores(query, allowed)],
            k=self.rrf_k,
        )
        top = np.argsort(-np.where(allowed, fused, -np.inf))[:k]
        return self.docs.iloc[top].assign(rrf_score=fused[top].round(4))
