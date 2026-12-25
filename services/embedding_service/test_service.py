"""Offline unit, parity, and FastAPI tests for the 384-dim embedding microservice."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

fastapi_test = pytest.importorskip("fastapi.testclient")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import download_onnx_model  # noqa: E402
import main as emb_main  # noqa: E402

SCRATCH_BENCH = Path(
    r"C:\Users\cmpra\.gemini\antigravity\brain\9cab6da8-0c65-4e4e-9f3c-1c2a88fed080\scratch\onnx_bench"
)
SCRATCH_MODEL = SCRATCH_BENCH / "model.onnx"
SCRATCH_TOK_POINTER = SCRATCH_BENCH / "tokenizer_path.txt"
SCRATCH_REF = SCRATCH_BENCH / "ref_pytorch.npy"
SCRATCH_TEXTS = SCRATCH_BENCH / "texts.json"

HAS_ONNX_ASSETS = (
    SCRATCH_MODEL.is_file()
    and SCRATCH_TOK_POINTER.is_file()
    and Path(SCRATCH_TOK_POINTER.read_text(encoding="utf-8").strip()).is_file()
    and SCRATCH_REF.is_file()
    and SCRATCH_TEXTS.is_file()
)


class _FakeModel:
    def encode(self, texts, **_kwargs):
        return np.ones((len(texts), 384), dtype=np.float32) * 2.0


def _reset_rate_buckets() -> None:
    with emb_main._rate_lock:
        emb_main._rate_buckets.clear()


def test_default_backend_remains_sentence_transformers() -> None:
    # Backward compatibility: default env stays PyTorch sentence_transformers.
    assert "sentence_transformers" in emb_main.SUPPORTED_BACKENDS
    assert "onnxruntime" in emb_main.SUPPORTED_BACKENDS
    assert emb_main.MICRO_BATCH_SIZE == 8
    assert emb_main.MAX_SEQ_LENGTH == 256
    assert emb_main.ORT_ENABLE_ARENA is False


def test_vercel_runtime_defaults_and_packaging(monkeypatch: pytest.MonkeyPatch) -> None:
    service_dir = Path(__file__).resolve().parent
    # Legacy requirements.txt must stay removed so Vercel cannot accidentally install PyTorch.
    assert not (service_dir / "requirements.txt").exists()
    assert (service_dir / "requirements-pytorch.txt").is_file()
    assert (service_dir / "requirements-onnx.txt").is_file()
    assert (service_dir / ".python-version").read_text(encoding="utf-8").strip() == "3.12"

    pyproject = (service_dir / "pyproject.toml").read_text(encoding="utf-8")
    assert 'entrypoint = "main:app"' in pyproject
    # Ensure sentence-transformers/torch only live in optional-dependencies, not main dependencies.
    main_section = pyproject.split("[project.optional-dependencies]", 1)[0]
    assert "onnxruntime" in main_section
    assert "tokenizers" in main_section
    assert "sentence-transformers" not in main_section
    assert "torch" not in main_section

    vercel_cfg = json.loads((service_dir / "vercel.json").read_text(encoding="utf-8"))
    assert vercel_cfg["functions"]["main.py"]["maxDuration"] == 60
    assert "test_service.py" in vercel_cfg["functions"]["main.py"]["excludeFiles"]
    assert "download_onnx_model.py" not in vercel_cfg["functions"]["main.py"]["excludeFiles"]

    # When VERCEL=1 and explicit overrides are unset, select ONNX and writable /tmp cache.
    monkeypatch.delenv("EMBEDDING_BACKEND", raising=False)
    monkeypatch.delenv("EMBEDDING_MODEL_CACHE_DIR", raising=False)
    monkeypatch.setenv("VERCEL", "1")
    assert emb_main._resolve_default_backend() == "onnxruntime"
    assert download_onnx_model.resolve_default_cache_dir().as_posix() == "/tmp/nexadocs_onnx"

    # Explicit env override still wins on Vercel.
    monkeypatch.setenv("EMBEDDING_BACKEND", "sentence_transformers")
    assert emb_main._resolve_default_backend() == "sentence_transformers"

    # Without VERCEL set, local fallback default remains sentence_transformers.
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("EMBEDDING_BACKEND", raising=False)
    assert emb_main._resolve_default_backend() == "sentence_transformers"


def test_health_and_auth_and_embedding_normalization(monkeypatch: pytest.MonkeyPatch) -> None:
    _reset_rate_buckets()
    monkeypatch.setattr(emb_main, "SERVICE_SECRET", "test-shared-secret")
    monkeypatch.setattr(emb_main, "_load_model", lambda: _FakeModel())

    client = fastapi_test.TestClient(emb_main.app)

    # /health exposes booleans/metadata only (never secret)
    h = client.get("/health")
    assert h.status_code == 200
    body = h.json()
    assert body["dimension"] == 384
    assert body["auth_configured"] is True
    assert body["micro_batch_size"] == 8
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


def test_invalid_backend_returns_safe_503(monkeypatch: pytest.MonkeyPatch) -> None:
    _reset_rate_buckets()
    monkeypatch.setattr(emb_main, "SERVICE_SECRET", "test-shared-secret")
    monkeypatch.setattr(emb_main, "BACKEND", "nonexistent_backend")
    monkeypatch.setattr(emb_main, "_loaded_model", None)

    client = fastapi_test.TestClient(emb_main.app)
    resp = client.post(
        "/embed",
        json={"inputs": ["hello"]},
        headers={"Authorization": "Bearer test-shared-secret"},
    )
    assert resp.status_code == 503
    assert "test-shared-secret" not in resp.text
    assert "nonexistent_backend" not in resp.text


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
    assert client.post("/embed", json={"inputs": [123]}, headers=headers).status_code == 422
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


def test_download_helper_refuses_http_and_bad_sha(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="non-HTTPS"):
        download_onnx_model._download_verified(
            "http://example.com/model.onnx", tmp_path / "model.onnx", "deadbeef"
        )

    existing = tmp_path / "fake.onnx"
    existing.write_bytes(b"corrupted")
    # Existing file with wrong SHA must be unlinked before failing offline download attempt.
    with pytest.raises(Exception):
        download_onnx_model._download_verified(
            "https://127.0.0.1:1/never.onnx", existing, "0" * 64
        )
    assert not existing.exists()


@pytest.mark.skipif(not HAS_ONNX_ASSETS, reason="Local ONNX FP32 scratch assets not present")
def test_onnx_backend_load_single_batch_and_pytorch_parity(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _reset_rate_buckets()
    tok_path = Path(SCRATCH_TOK_POINTER.read_text(encoding="utf-8").strip())
    texts = json.loads(SCRATCH_TEXTS.read_text(encoding="utf-8"))
    ref_pytorch = np.load(SCRATCH_REF)

    monkeypatch.setattr(emb_main, "SERVICE_SECRET", "test-onnx-secret")
    monkeypatch.setattr(emb_main, "BACKEND", "onnxruntime")
    monkeypatch.setattr(emb_main, "ONNX_MODEL_PATH", str(SCRATCH_MODEL))
    monkeypatch.setattr(emb_main, "ONNX_TOKENIZER_PATH", str(tok_path))
    monkeypatch.setattr(emb_main, "MICRO_BATCH_SIZE", 8)
    monkeypatch.setattr(emb_main, "ORT_ENABLE_ARENA", False)
    monkeypatch.setattr(emb_main, "_loaded_model", None)

    client = fastapi_test.TestClient(emb_main.app)
    headers = {"Authorization": "Bearer test-onnx-secret"}

    # Pre-load health check
    h0 = client.get("/health").json()
    assert h0["backend"] == "onnxruntime"
    assert h0["model_loaded"] is False

    # Single embedding test + PyTorch cosine parity
    r1 = client.post("/embed", json={"inputs": [texts[0]], "input_type": "query"}, headers=headers)
    assert r1.status_code == 200
    v1 = np.asarray(r1.json()["embeddings"], dtype=np.float32)
    assert v1.shape == (1, 384)
    assert abs(float(np.linalg.norm(v1[0])) - 1.0) < 1e-5
    assert float(np.dot(v1[0], ref_pytorch[0])) >= 0.99999

    # Post-load health check
    h1 = client.get("/health").json()
    assert h1["model_loaded"] is True

    # Batch > micro_batch_size (18 items => 3 micro-batches of 8, 8, 2)
    batch_texts = [texts[i % len(texts)] for i in range(18)]
    rb = client.post(
        "/embed", json={"inputs": batch_texts, "input_type": "document"}, headers=headers
    )
    assert rb.status_code == 200
    vb = np.asarray(rb.json()["embeddings"], dtype=np.float32)
    assert vb.shape == (18, 384)
    norms = np.linalg.norm(vb, axis=1)
    assert np.allclose(norms, 1.0, atol=1e-5)

    # Full cosine parity against PyTorch reference vectors
    cos_scores = np.sum(vb[: len(texts)] * ref_pytorch, axis=1)
    max_abs_diff = float(np.max(np.abs(vb[: len(texts)] - ref_pytorch)))
    assert float(cos_scores.min()) >= 0.99999
    assert max_abs_diff <= 1e-4

    # Invalid inputs still rejected with real ONNX backend enabled
    assert client.post("/embed", json={"inputs": ["   "]}, headers=headers).status_code == 422
    assert client.post("/embed", json={"inputs": []}, headers=headers).status_code == 422
