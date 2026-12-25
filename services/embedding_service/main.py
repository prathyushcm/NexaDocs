"""NexaDocs 384-dim Embedding Microservice (FastAPI + all-MiniLM-L6-v2).

Security & compatibility guarantees:
- Strictly serves `sentence-transformers/all-MiniLM-L6-v2` (384 dimensions, L2-normalized)
  matching the live Supabase `extensions.vector(384)` schema and `match_document_chunks` RPC.
- Authenticated via constant-time Bearer token comparison (`EMBEDDING_SERVICE_SECRET`).
- Enforces input validation (configurable `EMBEDDING_MAX_BATCH_SIZE`, default 64;
  configurable `EMBEDDING_MAX_TEXT_CHARS`, default 8,192), per-IP rate limiting,
  and never logs request texts or secrets.
- Supports `EMBEDDING_BACKEND=sentence_transformers` (exact PyTorch parity).
  Non-PyTorch backends are not yet implemented in this build.
"""

from __future__ import annotations

import hmac
import logging
import os
import threading
import time
from collections import defaultdict
from typing import Literal

import numpy as np
from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from pydantic import BaseModel, Field

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("nexadocs.embedding_service")

MODEL_NAME = os.getenv("EMBEDDING_MODEL_NAME", "all-MiniLM-L6-v2").strip() or "all-MiniLM-L6-v2"
EXPECTED_DIM = 384
MAX_BATCH_SIZE = max(1, int(os.getenv("EMBEDDING_MAX_BATCH_SIZE", "64")))
MAX_TEXT_CHARS = max(128, int(os.getenv("EMBEDDING_MAX_TEXT_CHARS", "8192")))
RATE_LIMIT_MAX = max(10, int(os.getenv("EMBEDDING_RATE_LIMIT_PER_MINUTE", "120")))
SERVICE_SECRET = os.getenv("EMBEDDING_SERVICE_SECRET", "").strip()
BACKEND = os.getenv("EMBEDDING_BACKEND", "sentence_transformers").strip().lower()

app = FastAPI(title="NexaDocs Embedding Service", version="1.0.0", docs_url=None, redoc_url=None)

_model_lock = threading.Lock()
_st_model = None
_rate_lock = threading.Lock()
_rate_buckets: dict[str, list[float]] = defaultdict(list)


def _normalize_rows(matrix: np.ndarray) -> np.ndarray:
    arr = np.asarray(matrix, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    if arr.shape[1] != EXPECTED_DIM:
        raise RuntimeError(f"Expected {EXPECTED_DIM}-dim embeddings, received {arr.shape[1]}.")
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    if np.any(norms <= 0) or not np.all(np.isfinite(arr)):
        raise RuntimeError("Generated embeddings contain zero-norm or non-finite values.")
    return arr / norms


def _load_model():
    global _st_model
    if _st_model is not None:
        return _st_model
    with _model_lock:
        if _st_model is not None:
            return _st_model
        if BACKEND != "sentence_transformers":
            raise RuntimeError(
                f"Unsupported EMBEDDING_BACKEND='{BACKEND}'. Use 'sentence_transformers' in this build."
            )
        from sentence_transformers import SentenceTransformer

        logger.info("Loading embedding model '%s'...", MODEL_NAME)
        started = time.perf_counter()
        _st_model = SentenceTransformer(MODEL_NAME)
        dim = int(_st_model.get_sentence_embedding_dimension())
        if dim != EXPECTED_DIM:
            _st_model = None
            raise RuntimeError(f"Model dimension mismatch: expected {EXPECTED_DIM}, got {dim}.")
        logger.info("Loaded '%s' (%d-dim) in %.2fs", MODEL_NAME, dim, time.perf_counter() - started)
        return _st_model


def _verify_auth(authorization: str | None = Header(default=None)) -> None:
    if not SERVICE_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="EMBEDDING_SERVICE_SECRET is not configured on this service.",
        )
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer authorization.",
        )
    presented = authorization[len("Bearer ") :].strip()
    if not hmac.compare_digest(presented, SERVICE_SECRET):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid bearer token.",
        )


def _check_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    cutoff = now - 60.0
    with _rate_lock:
        hits = [t for t in _rate_buckets[client_ip] if t > cutoff]
        if len(hits) >= RATE_LIMIT_MAX:
            _rate_buckets[client_ip] = hits
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Retry shortly.",
            )
        hits.append(now)
        _rate_buckets[client_ip] = hits
        if len(_rate_buckets) > 5000:
            stale = [ip for ip, ts_list in _rate_buckets.items() if all(t <= cutoff for t in ts_list)]
            for ip in stale:
                del _rate_buckets[ip]


class EmbedRequest(BaseModel):
    inputs: list[str] = Field(..., min_length=1)
    input_type: Literal["document", "query"] = "document"


class EmbedResponse(BaseModel):
    model: str
    dimension: int
    embeddings: list[list[float]]


@app.get("/health")
def health() -> dict[str, object]:
    return {
        "status": "ok",
        "model": MODEL_NAME,
        "dimension": EXPECTED_DIM,
        "backend": BACKEND,
        "model_loaded": _st_model is not None,
        "auth_configured": bool(SERVICE_SECRET),
    }


@app.post("/embed", response_model=EmbedResponse, dependencies=[Depends(_verify_auth)])
def embed(payload: EmbedRequest, request: Request) -> EmbedResponse:
    _check_rate_limit(request)

    if len(payload.inputs) > MAX_BATCH_SIZE:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Batch size exceeds limit of {MAX_BATCH_SIZE}.",
        )
    cleaned: list[str] = []
    for item in payload.inputs:
        text = (item or "").strip()
        if not text:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Input strings must be non-empty.",
            )
        if len(text) > MAX_TEXT_CHARS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Each input must be <= {MAX_TEXT_CHARS} characters.",
            )
        cleaned.append(text)

    model = _load_model()
    raw_vecs = model.encode(
        cleaned,
        batch_size=min(32, len(cleaned)),
        show_progress_bar=False,
        convert_to_numpy=True,
        normalize_embeddings=True,
    )
    normed = _normalize_rows(raw_vecs)
    return EmbedResponse(
        model=MODEL_NAME,
        dimension=EXPECTED_DIM,
        embeddings=normed.tolist(),
    )
