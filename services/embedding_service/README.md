# NexaDocs 384-dim Embedding Service (FastAPI)

Lightweight Python microservice serving **`sentence-transformers/all-MiniLM-L6-v2` (384-dim, L2-normalized)** vectors compatible with NexaDocs' existing Supabase `pgvector` schema (`document_embeddings` and `public.match_document_chunks`).

## Supported Backends (`EMBEDDING_BACKEND`)

| Backend | Dependencies | Model File | Default | Typical Memory (Windows Local) | Cosine Parity vs PyTorch |
| --- | --- | --- | --- | --- | --- |
| `sentence_transformers` | `requirements.txt` (PyTorch CPU) | `model.safetensors` | **Yes (local fallback)** | `~1,213–1,320 MB` private | `1.000000` (reference) |
| `onnxruntime` | `requirements-onnx.txt` (**no PyTorch**) | Official `onnx/model.onnx` FP32 | Docker default (`ARG EMBEDDING_BACKEND=onnxruntime`) | **`190.7 MB` RSS / `196.7 MB` private** (`224.5 MB` peak RSS, `micro_bs=8`, arena off) | **`1.000000` (`max_abs_diff = 0.000000`)** |

## Pinned ONNX Model Assets (Verified SHA-256)
Downloaded at Docker build time via `download_onnx_model.py` (stdlib only — never committed to Git):
- Repository: `sentence-transformers/all-MiniLM-L6-v2`
- Revision: `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`
- `onnx/model.onnx` (`90,405,214` B) — SHA-256: `6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452`
- `tokenizer.json` (`466,247` B) — SHA-256: `be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037`

## Environment Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `EMBEDDING_SERVICE_SECRET` | *(required)* | Shared Bearer token verified with `hmac.compare_digest` (`503` if unset) |
| `EMBEDDING_BACKEND` | `sentence_transformers` (in `main.py`) / `onnxruntime` (in `Dockerfile`) | Backend selection |
| `EMBEDDING_MICRO_BATCH_SIZE` | `8` | Micro-batch size cap inside ONNX `encode()` to bound peak activation RAM |
| `EMBEDDING_MAX_SEQ_LENGTH` | `256` | Token truncation length (matches `sentence_bert_config.json`) |
| `EMBEDDING_INTRA_OP_THREADS` / `EMBEDDING_INTER_OP_THREADS` | `1` / `1` | CPU thread limits |
| `EMBEDDING_ORT_ENABLE_ARENA` | `false` | Disables ORT CPU memory arena & pattern cache (saves `~21 MB` RSS / `~29 MB` private at steady state) |
| `EMBEDDING_PRELOAD` | `false` | Keep `false` on Render Free so `/health` responds immediately before first `/embed` |
| `EMBEDDING_MODEL_CACHE_DIR` | `/app/model_cache` (in `Dockerfile`) | Local cache path outside Git |
| `EMBEDDING_ONNX_MODEL_PATH` / `EMBEDDING_ONNX_TOKENIZER_PATH` | *(unset)* | Explicit override paths for cached assets |
| `PORT` | `7860` (in `Dockerfile`) | HTTP bind port (automatically injected by Render) |

## Security
- Every `POST /embed` request requires `Authorization: Bearer <EMBEDDING_SERVICE_SECRET>`.
- Never expose `EMBEDDING_SERVICE_SECRET` in browser/frontend code (`NEXT_PUBLIC_*`).
- `docs_url` and `redoc_url` are disabled; request text, local paths, and secrets are never logged.

## Local Run

### PyTorch Fallback (Default)
```powershell
py -3.14 services/embedding_service/run_local.py
```

### ONNX Runtime Locally
```powershell
$env:EMBEDDING_BACKEND = "onnxruntime"
py -3.14 services/embedding_service/download_onnx_model.py
py -3.14 services/embedding_service/run_local.py
```

## Render Free Deployment Configuration (Docker, 512 MB RAM)

> **Important:** Windows benchmark results do **not** guarantee Linux container memory limits. Build and verify the Linux Docker image on a Docker-capable machine before declaring production readiness.

1. Create a **New Web Service** on Render from `https://github.com/prathyushcm/NexaDocs` (`main`).
2. Settings:
   - **Root Directory:** `services/embedding_service`
   - **Runtime:** `Docker` (uses `Dockerfile`, defaulting `EMBEDDING_BACKEND=onnxruntime` with zero PyTorch)
   - **Instance Type:** `Free` (`512 MB` RAM, ~`0.1` vCPU, `750 hrs/mo`)
   - **Health Check Path:** `/health`
3. Environment Variables (set privately inside Render Dashboard):
   - `EMBEDDING_BACKEND=onnxruntime`
   - `EMBEDDING_SERVICE_SECRET=<same random 32-byte secret configured in Vercel>`
   - `EMBEDDING_MICRO_BATCH_SIZE=8`
   - `EMBEDDING_ORT_ENABLE_ARENA=false`
   - `EMBEDDING_INTRA_OP_THREADS=1`
   - `EMBEDDING_INTER_OP_THREADS=1`
   - `EMBEDDING_PRELOAD=false`
4. Expected Render Free limitations:
   - Sleeps after **15 minutes** of inactivity; cold wake takes **~50–60 seconds** (note: Next.js upload/chat timeouts may need to tolerate a wake-up probe if the service is asleep).
   - Shared **~0.1 vCPU**: a 64-chunk ingestion batch will be slower than local desktop CPU (`~5 s` locally → potentially `20–50 s` on `0.1` vCPU).
   - `512 MB` hard RAM limit: Linux container peak RSS must be verified with `docker stats` / Render metrics before production sign-off.
5. Set `EMBEDDING_SERVICE_URL=https://<your-render-service>.onrender.com` inside **Vercel → Project Settings → Environment Variables** (never use `localhost`).
