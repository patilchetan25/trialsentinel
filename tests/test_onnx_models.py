"""ONNX search models: pooling logic with a fake session, and parity with PyTorch on the real data."""

from pathlib import Path

import numpy as np
import pytest

from src.agent.onnx_models import OnnxCrossEncoder, OnnxEncoder

VECTORS = Path("data/documents/embeddings.npz")
DOCS = Path("data/documents/documents.parquet")


class FakeEncoding:
    def __init__(self, n_real, n_total):
        self.ids = [1] * n_total
        self.attention_mask = [1] * n_real + [0] * (n_total - n_real)
        self.type_ids = [0] * n_total


class FakeTokenizer:
    def encode_batch(self, items):
        return [
            FakeEncoding(2, 3),
            FakeEncoding(3, 3),
        ]  # the first item has one padding token


class FakeSession:
    def __init__(self, output):
        self.output = output

    def run(self, _, feeds):
        return [self.output]


def fake(cls, output):
    model = cls.__new__(cls)  # skip __init__: no model files
    model.tokenizer, model.session = FakeTokenizer(), FakeSession(output)
    model.inputs = {"input_ids", "attention_mask", "token_type_ids"}
    return model


def test_mean_pooling_ignores_padding_and_normalizes():
    hidden = np.array(
        [[[3.0, 0], [3.0, 0], [100.0, 100.0]], [[0, 1.0], [0, 2.0], [0, 3.0]]]
    )
    vectors = fake(OnnxEncoder, hidden).encode(["a", "b"])
    np.testing.assert_allclose(
        vectors, [[1.0, 0.0], [0.0, 1.0]]
    )  # padding (100, 100) left out


def test_cross_encoder_returns_raw_scores_in_order():
    scores = fake(OnnxCrossEncoder, np.array([[2.5], [-1.0]])).predict(
        [("q", "a"), ("q", "b")]
    )
    np.testing.assert_allclose(
        scores, [2.5, -1.0]
    )  # raw logits, no sigmoid (like CrossEncoder)


@pytest.mark.skipif(
    not VECTORS.exists(), reason="needs the document vectors (dvc pull / dvc repro)"
)
def test_onnx_query_vectors_match_the_stored_document_vectors():
    import pandas as pd
    import yaml

    with open("params.yaml") as f:
        params = yaml.safe_load(f)["retrieval"]
    texts = pd.read_parquet(DOCS)["text"].iloc[:50].tolist()
    stored = np.load(VECTORS)["vectors"][:50]
    cosine = (OnnxEncoder(params["model_name"]).encode(texts) * stored).sum(axis=1)
    assert cosine.min() > 0.9999  # the vectors made with PyTorch stay valid
