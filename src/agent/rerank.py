"""Stage 2 of retrieval: re-score the hybrid-search candidates with a cross-encoder."""

import pandas as pd

from src.agent.onnx_models import DEFAULT_ONNX_FILE, OnnxCrossEncoder


class Reranker:
    """Reads (query, candidate text) pairs together and scores true relevance."""

    def __init__(self, model_name: str, onnx_file: str = DEFAULT_ONNX_FILE):
        self.model = OnnxCrossEncoder(
            model_name, onnx_file
        )  # ONNX: same scores as PyTorch

    def rerank(self, query: str, candidates: pd.DataFrame, top_n: int) -> pd.DataFrame:
        """Best `top_n` candidates by relevance, keeping their hybrid rank for transparency."""
        pairs = [(query, text) for text in candidates["text"]]
        scores = self.model.predict(pairs, batch_size=32)
        ranked = candidates.assign(
            hybrid_rank=range(1, len(candidates) + 1),
            rerank_score=scores.round(3),
        )
        return ranked.sort_values("rerank_score", ascending=False).head(top_n)
