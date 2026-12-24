"""Unit tests for the local sentence-transformers embedding wrapper."""

from __future__ import annotations

import numpy as np
import pytest

from src.embeddings.embedding_model import EmbeddingModel


class _FakeSentenceTransformer:
    """Deterministic lightweight stub mirroring SentenceTransformer.encode()."""

    def get_sentence_embedding_dimension(self) -> int:
        return 4

    def encode(
        self,
        texts,
        batch_size=32,
        show_progress_bar=False,
        convert_to_numpy=True,
        normalize_embeddings=True,
    ):
        rows = []
        for t in texts:
            vec = np.array(
                [float(len(t)), float(t.count("a") + 1), float(t.count("e") + 1), 1.0],
                dtype=np.float32,
            )
            if normalize_embeddings:
                vec = vec / np.linalg.norm(vec)
            rows.append(vec)
        return np.vstack(rows)


def test_embed_texts_and_query_normalized() -> None:
    model = EmbeddingModel(model_name="fake-model")
    model._model = _FakeSentenceTransformer()

    vecs = model.embed_texts(["hello world", "neural networks"])
    assert vecs.shape == (2, 4)
    assert vecs.dtype == np.float32
    norms = np.linalg.norm(vecs, axis=1)
    assert np.allclose(norms, 1.0, atol=1e-5)

    q_vec = model.embed_query("what is rag?")
    assert q_vec.shape == (1, 4)
    assert np.isclose(np.linalg.norm(q_vec[0]), 1.0, atol=1e-5)


def test_embed_empty_query_raises() -> None:
    model = EmbeddingModel(model_name="fake-model")
    model._model = _FakeSentenceTransformer()
    with pytest.raises(ValueError, match="empty"):
        model.embed_query("   ")
