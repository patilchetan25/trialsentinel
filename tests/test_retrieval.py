"""Retrieval rules: RRF ordering and the leakage filter."""

import numpy as np
import pandas as pd

from src.agent.retrieval import allowed_mask, rrf


def test_rrf_rewards_documents_ranked_well_in_both_lists():
    bm25 = np.array([3.0, 2.0, 1.0])  # doc 0 best
    vector = np.array([0.1, 0.9, 0.5])  # doc 1 best
    fused = rrf([bm25, vector])
    assert fused.argmax() == 1  # doc 1: rank 2 + rank 1 beats doc 0: rank 1 + rank 3


def test_filtered_documents_get_no_votes():
    fused = rrf([np.array([1.0, -np.inf]), np.array([1.0, -np.inf])])
    assert fused[1] == 0.0


def test_leakage_filter_blocks_self_and_later_trials():
    docs = pd.DataFrame(
        {
            "nct_id": ["A", "B", "C"],
            "start_date": pd.to_datetime(["2010-01-01", "2015-01-01", "2020-01-01"]),
        }
    )
    allowed = allowed_mask(docs, before="2015-01-01", exclude_id="A")
    assert allowed.tolist() == [
        False,
        False,
        False,
    ]  # A = self, B = same day, C = later
    assert allowed_mask(docs, before="2016-01-01", exclude_id="A").tolist() == [
        False,
        True,
        False,
    ]
