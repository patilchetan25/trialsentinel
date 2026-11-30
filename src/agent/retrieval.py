"""Search past trials: keyword search (BM25), meaning search (embeddings), merged with RRF."""

import re

import numpy as np
import pandas as pd
from rank_bm25 import BM25Okapi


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
