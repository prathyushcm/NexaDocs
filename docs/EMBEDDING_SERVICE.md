# Embedding Service (`services/embedding_service/`)

FastAPI microservice serving **`sentence-transformers/all-MiniLM-L6-v2` (384-dim, L2-normalized)** vectors compatible with the live Supabase `extensions.vector(384)` schema and `public.match_document_chunks()` RPC.

## 1. Exact API Contract

Source: [../services/embedding_service/main.py](../services/embedding_service/main.py) (`main:app`).

### `GET /health` *(Public, non-sensitive)*
Returns HTTP `200`:
```json
{
  "status": "ok",
  "model": "all-MiniLM-L6-v2",
  "dimension": 384,
  "backend": "onnxruntime",
  "model_loaded": false,
  "auth_configured": true,
  "micro_batch_size": 8,
  "max_seq_length": 256,
  "onnx_cache_warm": false
}
```
*(Note: `onnx_cache_warm` is included only when `backend == "onnxruntime"`. Never exposes secrets or filesystem paths.)*

### `POST /embed` *(Bearer Auth Required)*
- **Headers:** `Authorization: Bearer <EMBEDDING_SERVICE_SECRET>`, `Content-Type: application/json`
- **Request (`EmbedRequest`):**
  ```json
  {
    "inputs": ["First chunk text.", "Second chunk text."],
    "input_type": "document"
  }
  ```
  - `inputs`: non-empty `list[str]` (max `EMBEDDING_MAX_BATCH_SIZE`, default `64`; each trimmed string non-empty and `<= 8192` chars)
  - `input_type`: `"document"` (default) or `"query"`
- **Response (`EmbedResponse`, HTTP `200`):**
  ```json
  {
    "model": "all-MiniLM-L6-v2",
    "dimension": 384,
    "embeddings": [[0.0123, -0.0456, "... (384 floats, L2 norm ≈ 1.0)"]]
  }
  ```
- **Error codes:** `401` (missing/wrong Bearer token), `422` (invalid/empty/oversized/excess batch), `429` (per-IP rate limit exceeded), `503` (secret unset or backend failed to load), `500` (inference failure).

---

## 2. Backends: ONNX Runtime FP32 vs PyTorch Fallback

| Attribute | `onnxruntime` (Vercel & Docker default) | `sentence_transformers` (Local fallback) |
| --- | --- | --- |
| Selection | Auto-selected when `VERCEL=1` or `EMBEDDING_BACKEND=onnxruntime` | Default when `VERCEL` is unset |
| Dependencies | `pyproject.toml` / `requirements-onnx.txt` (zero PyTorch/CUDA) | `requirements-pytorch.txt` |
| Model file | Official `onnx/model.onnx` (`90,405,214` B) + `tokenizer.json` (`466,247` B) | `model.safetensors` (`90.87 MB`) |
| Windows load time | `~0.41–0.60 s` | `10.04 s` |
| Windows memory (64 chunks) | **`192.2 MB` RSS / `197.5 MB` private** (`227.9 MB` peak, `micro_bs=8`, arena off) | `~1,213–1,320 MB` private |
| Cosine parity vs PyTorch | **`1.000000`** (`max_abs_diff = 0.000000`) | Reference |

---

## 3. Pinned Model Assets & Caching Strategy

Source: [../services/embedding_service/download_onnx_model.py](../services/embedding_service/download_onnx_model.py) (stdlib-only HTTPS, atomic `.tmp` rename):
- **Repo:** `sentence-transformers/all-MiniLM-L6-v2`
- **Pinned Revision:** `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`
- **`onnx/model.onnx` SHA-256:** `6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452`
- **`tokenizer.json` SHA-256:** `be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037`
- **Cache path:** `/tmp/nexadocs_onnx` when `VERCEL=1` (writable `500 MB` ephemeral `/tmp`, leaving `>413 MB` free); `~/.cache/nexadocs_onnx` locally. Never committed to Git (`*.onnx` and `model_cache/` ignored).
- **Warm reuse:** Module-level `_loaded_model` stays resident in memory across warm invocations, never re-downloading per request.
- **Inference safety:** Serialized via `_lock` so concurrent requests cannot double activation memory; CPU threads capped (`OMP_NUM_THREADS=1`, `intra_op=1`, `inter_op=1`); CPU memory arena disabled by default (saved `21.1 MB` RSS / `28.7 MB` private across 3×64-chunk rounds in Windows benchmarks).

For full benchmark data, see [reports/ONNX_BENCHMARK_REPORT.md](reports/ONNX_BENCHMARK_REPORT.md).
