"""Reranker logic, with a fake model (fast, no download)."""

import numpy as np
import pandas as pd

from src.agent.rerank import Reranker


class FakeCrossEncoder:
    def predict(self, pairs, batch_size=32):
        return np.array(
            [len(text) for _, text in pairs], dtype=float
        )  # longer = "more relevant"


def test_rerank_sorts_by_score_and_keeps_hybrid_rank():
    reranker = Reranker.__new__(Reranker)  # skip __init__ (no model download)
    reranker.model = FakeCrossEncoder()
    candidates = pd.DataFrame({"nct_id": ["A", "B", "C"], "text": ["x", "xxx", "xx"]})
    top = reranker.rerank("query", candidates, top_n=2)
    assert top["nct_id"].tolist() == ["B", "C"]
    assert top["hybrid_rank"].tolist() == [2, 3]
