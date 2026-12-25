"""Offline unit tests for the FastAPI 384-dim embedding microservice."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

fastapi_test = pytest.importorskip("fastapi.testclient")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import main as emb_main  # noqa: E402


class _FakeModel:
    def encode(self, texts, **_kwargs):
        return np.ones((len(texts), 384), dtype=np.float32) * 2.0


def _reset_rate_buckets() -> None:
    with emb_main._rate_lock:
        emb_main._rate_buckets.clear()


def test_health_and_auth_and_embedding_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    _reset_rate_buckets()
    monkeypatch.setattr(emb_main, "SERVICE_SECRET", "test-shared-secret")
    monkeypatch.setattr(emb_main, "_load_model", lambda: _FakeModel())

    client = fastapi_test.TestClient(emb_main.app)

    # /health exposes booleans only (never secret)
    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["dimension"] == 384
    assert h.json()["auth_configured"] is True
    assert "test-shared-secret" not in h.text

    # Unauthenticated / wrong / malformed bearer token rejected
    assert client.post("/embed", json={"inputs": ["hi"]}).status_code == 401
    assert (
        client.post(
            "/embed",
            json={"inputs": ["hi"]},
            headers={"Authorization": "Basic abc"},
        ).status_code
        == 401
    )
    assert (
        client.post(
            "/embed",
            json={"inputs": ["hi"]},
            headers={"Authorization": "Bearer wrong"},
        ).status_code
        == 401
    )

    # Authorized batch request returns L2-normalized 384-dim vectors
    resp = client.post(
        "/embed",
        json={"inputs": ["hello nexadocs", "second chunk"], "input_type": "document"},
        headers={"Authorization": "Bearer test-shared-secret"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["dimension"] == 384
    assert len(data["embeddings"]) == 2
    for row in data["embeddings"]:
        vec = np.asarray(row, dtype=np.float32)
        assert vec.shape == (384,)
        assert abs(float(np.linalg.norm(vec)) - 1.0) < 1e-5


def test_unconfigured_secret_returns_503(monkeypatch: pytest.MonkeyPatch) -> None:
    _reset_rate_buckets()
    monkeypatch.setattr(emb_main, "SERVICE_SECRET", "")
    client = fastapi_test.TestClient(emb_main.app)

    assert client.get("/health").json()["auth_configured"] is False
    resp = client.post("/embed", json={"inputs": ["hello"]})
    assert resp.status_code == 503


def test_input_validation_rejects_empty_oversized_and_excess_batch(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _reset_rate_buckets()
    monkeypatch.setattr(emb_main, "SERVICE_SECRET", "test-shared-secret")
    monkeypatch.setattr(emb_main, "MAX_BATCH_SIZE", 2)
    monkeypatch.setattr(emb_main, "MAX_TEXT_CHARS", 20)
    monkeypatch.setattr(emb_main, "_load_model", lambda: _FakeModel())

    client = fastapi_test.TestClient(emb_main.app)
    headers = {"Authorization": "Bearer test-shared-secret"}

    assert client.post("/embed", json={"inputs": []}, headers=headers).status_code == 422
    assert client.post("/embed", json={"inputs": ["   "]}, headers=headers).status_code == 422
    assert (
        client.post("/embed", json={"inputs": ["x" * 21]}, headers=headers).status_code == 422
    )
    assert (
        client.post("/embed", json={"inputs": ["a", "b", "c"]}, headers=headers).status_code == 422
    )


def test_rate_limit_returns_429(monkeypatch: pytest.MonkeyPatch) -> None:
    _reset_rate_buckets()
    monkeypatch.setattr(emb_main, "SERVICE_SECRET", "test-shared-secret")
    monkeypatch.setattr(emb_main, "RATE_LIMIT_MAX", 2)
    monkeypatch.setattr(emb_main, "_load_model", lambda: _FakeModel())

    client = fastapi_test.TestClient(emb_main.app)
    headers = {"Authorization": "Bearer test-shared-secret"}

    assert client.post("/embed", json={"inputs": ["one"]}, headers=headers).status_code == 200
    assert client.post("/embed", json={"inputs": ["two"]}, headers=headers).status_code == 200
    assert client.post("/embed", json={"inputs": ["three"]}, headers=headers).status_code == 429


def test_normalize_rows_guards_dimension_and_non_finite() -> None:
    with pytest.raises(RuntimeError, match="Expected 384"):
        emb_main._normalize_rows(np.ones((1, 128), dtype=np.float32))
    with pytest.raises(RuntimeError, match="zero-norm|non-finite"):
        emb_main._normalize_rows(np.zeros((1, 384), dtype=np.float32))
    bad = np.ones((1, 384), dtype=np.float32)
    bad[0, 0] = np.nan
    with pytest.raises(RuntimeError, match="zero-norm|non-finite"):
        emb_main._normalize_rows(bad)
