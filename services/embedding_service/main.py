"""NexaDocs 384-dim Embedding Microservice (FastAPI + all-MiniLM-L6-v2).

Security & compatibility guarantees:
- Strictly serves `sentence-transformers/all-MiniLM-L6-v2` (384 dimensions, L2-normalized)
  matching the live Supabase `extensions.vector(384)` schema and `match_document_chunks` RPC.
- Authenticated via constant-time Bearer token comparison (`EMBEDDING_SERVICE_SECRET`).
- Enforces input validation (configurable `EMBEDDING_MAX_BATCH_SIZE`, default 64;
  configurable `EMBEDDING_MAX_TEXT_CHARS`, default 8,192), per-IP rate limiting,
  and never logs request texts, local file paths, or secrets.
- Supports two compatible backends via `EMBEDDING_BACKEND`:
  - `sentence_transformers` (default — preserves local PyTorch behavior).
  - `onnxruntime` (optional — official FP32 ONNX weights with exact PyTorch cosine parity,
    micro-batch size 8, single-threaded CPU execution, and memory arena disabled by default
    to fit 512 MB free-tier containers such as Render Free).
"""

from __future__ import annotations

import hmac
import logging
import os
import threading
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

# Control CPU thread pools before importing numpy / onnxruntime / torch.
_DEFAULT_THREADS = str(max(1, min(int(os.getenv("EMBEDDING_INTRA_OP_THREADS", "1")), 8)))
os.environ.setdefault("OMP_NUM_THREADS", _DEFAULT_THREADS)
os.environ.setdefault("OPENBLAS_NUM_THREADS", _DEFAULT_THREADS)
os.environ.setdefault("MKL_NUM_THREADS", _DEFAULT_THREADS)

import numpy as np
from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from pydantic import BaseModel, Field

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("nexadocs.embedding_service")


def _parse_bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    val = raw.strip().lower()
    if val in {"1", "true", "yes", "on"}:
        return True
    if val in {"0", "false", "no", "off"}:
        return False
    return default


def _resolve_default_backend() -> str:
    explicit = os.getenv("EMBEDDING_BACKEND", "").strip().lower()
    if explicit:
        return explicit
    # Production Vercel Python runtime always uses lightweight ONNX FP32 by default.
    if os.getenv("VERCEL", "").strip():
        return "onnxruntime"
    return "sentence_transformers"


MODEL_NAME = os.getenv("EMBEDDING_MODEL_NAME", "all-MiniLM-L6-v2").strip() or "all-MiniLM-L6-v2"
EXPECTED_DIM = 384
MAX_BATCH_SIZE = max(1, int(os.getenv("EMBEDDING_MAX_BATCH_SIZE", "64")))
MICRO_BATCH_SIZE = max(1, min(int(os.getenv("EMBEDDING_MICRO_BATCH_SIZE", "8")), 64))
MAX_SEQ_LENGTH = max(16, min(int(os.getenv("EMBEDDING_MAX_SEQ_LENGTH", "256")), 512))
MAX_TEXT_CHARS = max(128, int(os.getenv("EMBEDDING_MAX_TEXT_CHARS", "8192")))
RATE_LIMIT_MAX = max(10, int(os.getenv("EMBEDDING_RATE_LIMIT_PER_MINUTE", "120")))
INTRA_OP_THREADS = max(1, min(int(os.getenv("EMBEDDING_INTRA_OP_THREADS", "1")), 8))
INTER_OP_THREADS = max(1, min(int(os.getenv("EMBEDDING_INTER_OP_THREADS", "1")), 4))
ORT_ENABLE_ARENA = _parse_bool_env("EMBEDDING_ORT_ENABLE_ARENA", False)
PRELOAD_MODEL = _parse_bool_env("EMBEDDING_PRELOAD", False)
SERVICE_SECRET = os.getenv("EMBEDDING_SERVICE_SECRET", "").strip()
BACKEND = _resolve_default_backend()
ONNX_MODEL_PATH = os.getenv("EMBEDDING_ONNX_MODEL_PATH", "").strip()
ONNX_TOKENIZER_PATH = os.getenv("EMBEDDING_ONNX_TOKENIZER_PATH", "").strip()
MODEL_CACHE_DIR = os.getenv("EMBEDDING_MODEL_CACHE_DIR", "").strip()

SUPPORTED_BACKENDS = {"sentence_transformers", "onnxruntime"}

_model_lock = threading.Lock()
_loaded_model = None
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


def _mean_pool(last_hidden_state: np.ndarray, attention_mask: np.ndarray) -> np.ndarray:
    mask = attention_mask.astype(np.float32)[..., None]
    summed = np.sum(last_hidden_state * mask, axis=1)
    counts = np.clip(np.sum(mask, axis=1), 1e-9, None)
    return summed / counts


def _resolve_onnx_paths() -> tuple[Path, Path]:
    if ONNX_MODEL_PATH or ONNX_TOKENIZER_PATH:
        if not (ONNX_MODEL_PATH and ONNX_TOKENIZER_PATH):
            raise RuntimeError(
                "Both EMBEDDING_ONNX_MODEL_PATH and EMBEDDING_ONNX_TOKENIZER_PATH must be set together."
            )
        model_path = Path(ONNX_MODEL_PATH)
        tok_path = Path(ONNX_TOKENIZER_PATH)
        if not model_path.is_file() or not tok_path.is_file():
            raise RuntimeError("Configured ONNX model or tokenizer file does not exist.")
        return model_path, tok_path

    if MODEL_CACHE_DIR:
        candidate_model = Path(MODEL_CACHE_DIR) / "model.onnx"
        candidate_tok = Path(MODEL_CACHE_DIR) / "tokenizer.json"
        if candidate_model.is_file() and candidate_tok.is_file():
            return candidate_model, candidate_tok

    from download_onnx_model import ensure_onnx_assets

    return ensure_onnx_assets(cache_dir=MODEL_CACHE_DIR or None)


class _OnnxMiniLMEmbedder:
    """Thread-safe FP32 ONNX Runtime wrapper matching SentenceTransformer parity."""

    def __init__(
        self,
        model_path: Path,
        tokenizer_path: Path,
        *,
        max_seq_length: int = MAX_SEQ_LENGTH,
        micro_batch_size: int = MICRO_BATCH_SIZE,
        intra_op_threads: int = INTRA_OP_THREADS,
        inter_op_threads: int = INTER_OP_THREADS,
        enable_arena: bool = ORT_ENABLE_ARENA,
    ) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self._lock = threading.Lock()
        self._micro_batch_size = max(1, micro_batch_size)
        self._tokenizer = Tokenizer.from_file(str(tokenizer_path))
        self._tokenizer.enable_truncation(max_length=max_seq_length)
        self._tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = intra_op_threads
        opts.inter_op_num_threads = inter_op_threads
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        opts.enable_cpu_mem_arena = enable_arena
        opts.enable_mem_pattern = enable_arena

        self._session = ort.InferenceSession(
            str(model_path),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        self._input_names = {inp.name for inp in self._session.get_inputs()}

        # Sanity-verify embedding dimension on load.
        probe = self.encode(["dimension probe"], batch_size=1)
        if probe.shape != (1, EXPECTED_DIM):
            raise RuntimeError(
                f"Model dimension mismatch: expected {EXPECTED_DIM}, got {probe.shape[1]}."
            )

    def encode(
        self,
        texts: list[str],
        batch_size: int | None = None,
        **_kwargs,
    ) -> np.ndarray:
        step = max(1, min(batch_size or self._micro_batch_size, self._micro_batch_size))
        batches: list[np.ndarray] = []
        # Serialize inference so concurrent requests cannot multiply activation RAM on 512 MB hosts.
        with self._lock:
            for start in range(0, len(texts), step):
                chunk = texts[start : start + step]
                encs = self._tokenizer.encode_batch(chunk)
                input_ids = np.asarray([e.ids for e in encs], dtype=np.int64)
                attention_mask = np.asarray([e.attention_mask for e in encs], dtype=np.int64)
                feed: dict[str, np.ndarray] = {
                    "input_ids": input_ids,
                    "attention_mask": attention_mask,
                }
                if "token_type_ids" in self._input_names:
                    feed["token_type_ids"] = np.asarray([e.type_ids for e in encs], dtype=np.int64)

                output = self._session.run(None, feed)[0]
                pooled = output if output.ndim == 2 else _mean_pool(output, attention_mask)
                batches.append(_normalize_rows(pooled))
        return np.vstack(batches) if len(batches) > 1 else batches[0]


def _load_model():
    global _loaded_model
    if _loaded_model is not None:
        return _loaded_model
    with _model_lock:
        if _loaded_model is not None:
            return _loaded_model
        if BACKEND not in SUPPORTED_BACKENDS:
            raise RuntimeError(
                f"Unsupported EMBEDDING_BACKEND='{BACKEND}'. "
                f"Use one of: {', '.join(sorted(SUPPORTED_BACKENDS))}."
            )

        started = time.perf_counter()
        if BACKEND == "onnxruntime":
            logger.info(
                "Loading ONNX Runtime embedding model '%s' (micro_bs=%d, max_seq=%d, threads=%d, arena=%s)...",
                MODEL_NAME,
                MICRO_BATCH_SIZE,
                MAX_SEQ_LENGTH,
                INTRA_OP_THREADS,
                ORT_ENABLE_ARENA,
            )
            model_path, tok_path = _resolve_onnx_paths()
            _loaded_model = _OnnxMiniLMEmbedder(model_path, tok_path)
            logger.info(
                "Loaded ONNX '%s' (%d-dim) in %.2fs",
                MODEL_NAME,
                EXPECTED_DIM,
                time.perf_counter() - started,
            )
            return _loaded_model

        from sentence_transformers import SentenceTransformer

        logger.info("Loading PyTorch embedding model '%s'...", MODEL_NAME)
        model = SentenceTransformer(MODEL_NAME)
        dim = int(model.get_sentence_embedding_dimension())
        if dim != EXPECTED_DIM:
            raise RuntimeError(f"Model dimension mismatch: expected {EXPECTED_DIM}, got {dim}.")
        _loaded_model = model
        logger.info(
            "Loaded PyTorch '%s' (%d-dim) in %.2fs",
            MODEL_NAME,
            dim,
            time.perf_counter() - started,
        )
        return _loaded_model


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    if BACKEND not in SUPPORTED_BACKENDS:
        logger.error("Invalid EMBEDDING_BACKEND='%s'; /embed requests will return 503.", BACKEND)
    if not SERVICE_SECRET:
        logger.warning("EMBEDDING_SERVICE_SECRET is not set; /embed requests will return 503.")
    if PRELOAD_MODEL and BACKEND in SUPPORTED_BACKENDS:
        try:
            _load_model()
        except Exception as exc:
            logger.error("Preload failed (%s); service remains up for lazy retry.", type(exc).__name__)
    yield


app = FastAPI(
    title="NexaDocs Embedding Service",
    version="1.1.0",
    docs_url=None,
    redoc_url=None,
    lifespan=_lifespan,
)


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


def _is_onnx_cache_warm() -> bool:
    if ONNX_MODEL_PATH and ONNX_TOKENIZER_PATH:
        return Path(ONNX_MODEL_PATH).is_file() and Path(ONNX_TOKENIZER_PATH).is_file()
    from download_onnx_model import resolve_default_cache_dir

    cache_dir = Path(MODEL_CACHE_DIR) if MODEL_CACHE_DIR else resolve_default_cache_dir()
    return (cache_dir / "model.onnx").is_file() and (cache_dir / "tokenizer.json").is_file()


@app.get("/health")
def health() -> dict[str, object]:
    payload: dict[str, object] = {
        "status": "ok",
        "model": MODEL_NAME,
        "dimension": EXPECTED_DIM,
        "backend": BACKEND,
        "model_loaded": _loaded_model is not None,
        "auth_configured": bool(SERVICE_SECRET),
        "micro_batch_size": MICRO_BATCH_SIZE,
        "max_seq_length": MAX_SEQ_LENGTH,
    }
    if BACKEND == "onnxruntime":
        payload["onnx_cache_warm"] = _is_onnx_cache_warm()
    return payload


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
        if not isinstance(item, str):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Input items must be strings.",
            )
        text = item.strip()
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

    try:
        model = _load_model()
    except Exception as exc:
        logger.error("Embedding backend load failed (%s): %s", type(exc).__name__, exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Embedding model is unavailable. Check service configuration and logs.",
        ) from exc

    try:
        raw_vecs = model.encode(
            cleaned,
            batch_size=min(MICRO_BATCH_SIZE if BACKEND == "onnxruntime" else 32, len(cleaned)),
            show_progress_bar=False,
            convert_to_numpy=True,
            normalize_embeddings=True,
        )
        normed = _normalize_rows(raw_vecs)
    except Exception as exc:
        logger.error("Embedding inference failed (%s)", type(exc).__name__)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Embedding inference failed.",
        ) from exc

    return EmbedResponse(
        model=MODEL_NAME,
        dimension=EXPECTED_DIM,
        embeddings=normed.tolist(),
    )
