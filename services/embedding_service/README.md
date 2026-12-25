# NexaDocs 384-dim Embedding Service (FastAPI + Vercel Python)

Lightweight FastAPI microservice serving **`sentence-transformers/all-MiniLM-L6-v2` (384-dim, L2-normalized)** vectors compatible with NexaDocs' existing Supabase `pgvector` schema (`document_embeddings` and `public.match_document_chunks`).

## Two-Project Vercel Architecture (Vercel Only)

Deploy this directory as **Project B** alongside `web/` (**Project A**) from the same GitHub repository (`prathyushcm/NexaDocs`, branch `main`):

- **Root Directory:** `services/embedding_service`
- **Runtime:** Native Vercel Python (`3.12` via `.python-version`)
- **Entrypoint:** `main:app` (`[tool.vercel]` in `pyproject.toml`)
- **Dependencies:** `pyproject.toml` installs **ONNX Runtime FP32 only** (zero PyTorch / `sentence-transformers` / CUDA; `requirements.txt` was replaced by `pyproject.toml`, `requirements-onnx.txt`, and `requirements-pytorch.txt` to eliminate ambiguous installs)
- **Model Cache:** Downloaded once per cold container into writable `/tmp/nexadocs_onnx` (`500 MB` ephemeral `/tmp` limit; `86.7 MB` used) with SHA-256 verification and held in module memory across warm invocations
- **Exclusions:** `.vercelignore` and `vercel.json` exclude tests, Docker-only files, `run_local.py`, `README.md`, and `requirements-*.txt`

### Vercel Environment Variables (Names Only)
- `EMBEDDING_BACKEND=onnxruntime` *(also auto-selected when `VERCEL=1`)*
- `EMBEDDING_SERVICE_SECRET` *(same random 32-byte secret configured in Project A / `web/`)*
- Optional overrides: `EMBEDDING_MODEL_CACHE_DIR=/tmp/nexadocs_onnx`, `EMBEDDING_MICRO_BATCH_SIZE=8`, `EMBEDDING_ORT_ENABLE_ARENA=false`, `EMBEDDING_INTRA_OP_THREADS=1`, `EMBEDDING_INTER_OP_THREADS=1`, `EMBEDDING_PRELOAD=false`

## Supported Backends (`EMBEDDING_BACKEND`)

| Backend | Dependencies | Model File | Default | Memory (Windows Local) | Cosine Parity vs PyTorch |
| --- | --- | --- | --- | --- | --- |
| `sentence_transformers` | `requirements-pytorch.txt` (PyTorch CPU) | `model.safetensors` | Local fallback (when `VERCEL` unset) | `~1,213–1,320 MB` private | `1.000000` (reference) |
| `onnxruntime` | `pyproject.toml` / `requirements-onnx.txt` (**no PyTorch**) | Official `onnx/model.onnx` FP32 | **Vercel (`VERCEL=1`)** & Docker default | **`192.2 MB` RSS / `197.5 MB` private** (`227.9 MB` peak RSS) | **`1.000000` (`max_abs_diff = 0.000000`)** |

## Pinned ONNX Model Assets (Verified SHA-256)
Downloaded into `/tmp/nexadocs_onnx` (Vercel) or `~/.cache/nexadocs_onnx` (local) via stdlib-only `download_onnx_model.py` (never committed to Git):
- Repository: `sentence-transformers/all-MiniLM-L6-v2`
- Revision: `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`
- `onnx/model.onnx` (`90,405,214` B) — SHA-256: `6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452`
- `tokenizer.json` (`466,247` B) — SHA-256: `be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037`

## Security
- Every `POST /embed` request requires `Authorization: Bearer <EMBEDDING_SERVICE_SECRET>` (constant-time `hmac.compare_digest`; `503` if unset, `401` if invalid).
- Server-to-server HTTPS only from Project A (`web/`) Route Handlers; never expose `EMBEDDING_SERVICE_SECRET` in `NEXT_PUBLIC_*`.
- `docs_url` and `redoc_url` are disabled; request text, local paths, and secrets are never logged.

## Local Run

### PyTorch Fallback (Default Locally)
```powershell
py -3.14 services/embedding_service/run_local.py
```

### ONNX Runtime Locally
```powershell
$env:EMBEDDING_BACKEND = "onnxruntime"
py -3.14 services/embedding_service/download_onnx_model.py
py -3.14 services/embedding_service/run_local.py
```

## Vercel Hobby Fluid Compute Limits (Verified 2026)
- **Memory / CPU:** `2 GB` RAM / `1 vCPU` (`~9×` headroom over `~228 MB` peak ONNX RSS)
- **Max Duration:** `300 s` default/max on Fluid Compute (`vercel.json` pins `maxDuration: 60` to match Next.js caller timeout)
- **Uncompressed Python Bundle Limit:** `500 MB` standard (estimated ONNX transitive deps `~154 MB`, leaving `>345 MB` headroom; Fluid Compute Large Functions beta supports up to `5 GB`)
- **Writable `/tmp`:** `500 MB` ephemeral per instance (`model.onnx` + `tokenizer.json` = `86.7 MB`, leaving `>413 MB` free)
