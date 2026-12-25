# NexaDocs — ONNX Embedding Backend Production Readiness Report

**Date:** 2026-12-25
**Repository:** `D:\Projects\document-qa-assistant`
**Scope:** Optional `EMBEDDING_BACKEND=onnxruntime` FP32 backend for `services/embedding_service/` (no Git commit/push, no deployment, no paid services, no Supabase changes).

## Verdict

**`IMPLEMENTATION COMPLETE — NOT YET LINUX/DOCKER VERIFIED`**

Windows unit, parity, memory, and live `uvicorn` HTTP tests all passed with **exact `1.000000` cosine parity** against PyTorch and **`192.2 MB` RSS / `197.5 MB` private / `227.9 MB` peak RSS** (vs `~1,320 MB` private with PyTorch). Because Docker is **not installed** on this machine, the Linux Docker image was **not built or tested**; per your requirement, full production readiness is **not** claimed until Linux/Docker verification passes.

---

## 1. Implementation Summary

### Files Modified / Added
| Path | Status | Purpose |
| --- | --- | --- |
| [services/embedding_service/main.py](../../services/embedding_service/main.py) | Modified | Added optional `EMBEDDING_BACKEND=onnxruntime` (`_OnnxMiniLMEmbedder`) alongside unchanged default `sentence_transformers`; thread-pool caps set before `numpy` import; micro-batching (`default=8`); inference lock (`_lock`) preventing concurrent RAM spikes; arena off by default; safe `503`/`500` error handling without leaking paths/secrets; backward-compatible `/health` and `/embed` schemas; lazy load by default (`EMBEDDING_PRELOAD=false`). |
| [services/embedding_service/download_onnx_model.py](../../services/embedding_service/download_onnx_model.py) | Added | Stdlib-only HTTPS downloader verifying exact SHA-256 checksums for pinned Hugging Face revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`. Atomic `.tmp` rename; refuses non-HTTPS URLs. |
| [services/embedding_service/requirements-onnx.txt](../../services/embedding_service/requirements-onnx.txt) | Added | Lightweight ONNX runtime dependencies only (`fastapi`, `uvicorn`, `numpy`, `pydantic`, `onnxruntime`, `tokenizers`) — **zero `torch`, `transformers`, `sentence-transformers`, or `huggingface-hub`**. |
| [services/embedding_service/Dockerfile](../../services/embedding_service/Dockerfile) | Modified | Defaults `ARG EMBEDDING_BACKEND=onnxruntime` (still supports `--build-arg EMBEDDING_BACKEND=sentence_transformers`). Downloads & SHA-256-verifies `model.onnx` + `tokenizer.json` into `/app/model_cache` at build time; non-root `appuser` (UID `1000`); `exec uvicorn ... --host 0.0.0.0 --port ${PORT:-7860} --workers 1`; stdlib `HEALTHCHECK`. |
| [services/embedding_service/.dockerignore](../../services/embedding_service/.dockerignore) | Added | Excludes caches, tests, `.env*`, and accidental local weights from Docker build context. |
| [services/embedding_service/test_service.py](../../services/embedding_service/test_service.py) | Modified | Expanded from 5 to 9 tests covering default backend preservation, ONNX load, single & batch (`18 > 8`) embedding, 384-dim L2 norms, PyTorch cosine parity, invalid backend safe `503`, non-string/empty/whitespace/oversized `422`, rate limit `429`, and downloader HTTPS/SHA-256 guards. |
| [services/embedding_service/README.md](../../services/embedding_service/README.md) | Modified | Documents both backends, pinned checksums, env vars, local commands, Render Free configuration, and free-tier limitations. |
| [.gitignore](../../.gitignore) | Modified | Added `*.onnx` and `model_cache/` so downloaded model weights can never be committed. |

### Pinned Official Model Assets (Never Committed to Git)
- **Repository:** `sentence-transformers/all-MiniLM-L6-v2`
- **Verified Revision:** `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` (confirmed HTTP `200` for both files)
- **`onnx/model.onnx`:** `90,405,214` B — SHA-256 `6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452`
- **`tokenizer.json`:** `466,247` B — SHA-256 `be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037`
- Verified `sentence_bert_config.json` (`max_seq_length: 256`, `do_lower_case: false`) and `1_Pooling/config.json` (`word_embedding_dimension: 384`, `pooling_mode_mean_tokens: true`).

### Backward Compatibility Guarantees
- `EMBEDDING_BACKEND` in `main.py` still defaults to `sentence_transformers` (local PyTorch fallback unchanged).
- `requirements.txt` for PyTorch fallback is untouched.
- Exact same API request/response schema (`POST /embed` -> `model`, `dimension: 384`, `embeddings`; `GET /health` keeps all prior keys).
- Zero changes to Supabase schema, `vector(384)` column, `match_document_chunks` RPC, existing stored embeddings, or Next.js frontend code.

---

## 2. CPU Memory Arena Benchmark (Confirmed Before Setting Default)

Measured offline on Windows (Python `3.14.7`, `onnxruntime 1.32.0`, `fastapi`, `uvicorn`, `tokenizers`, `OMP_NUM_THREADS=1`, 3 rounds × 64 long chunks at `micro_batch_size=8`):

| Configuration | After Load (`RSS` / `Private`) | After 3×64 Chunks (`RSS` / `Private`) | Peak RSS | 64-Chunk Round Times |
| --- | ---: | ---: | ---: | --- |
| `enable_cpu_mem_arena=True` + `enable_mem_pattern=True` | `183.0` / `189.5 MB` | `211.8` / `225.4 MB` | `224.6 MB` | `3.81 s`, `3.92 s`, `3.71 s` |
| **`enable_cpu_mem_arena=False` + `enable_mem_pattern=False` (chosen default)** | **`182.4` / `188.8 MB`** | **`190.7` / `196.7 MB`** | **`224.5 MB`** | `5.22 s`, `5.40 s`, `4.38 s` |

**Finding:** Disabling the CPU memory arena saves **`21.1 MB` RSS / `28.7 MB` private** retained memory across repeated 64-chunk batches (preventing arena fragmentation growth on `512 MB` hosts), with a modest CPU speed trade-off. Configurable via `EMBEDDING_ORT_ENABLE_ARENA`.

---

## 3. Verification & Test Results (Windows Local)

| Check | Result | Details |
| --- | --- | --- |
| `py_compile` (`main.py`, `download_onnx_model.py`, `test_service.py`) | **PASS** | `PY_COMPILE_EXIT=0` |
| `pytest services/embedding_service/test_service.py -v` | **PASS** | **`9/9` passed** (`5.03 s`) — includes model load, single embedding, batch `18` (`3` micro-batches: `8+8+2`), empty/whitespace/non-string/oversized `422`, `401`, `429`, `503` unconfigured secret & bad backend, SHA-256/HTTPS guards, 384-dim L2 norms, and PyTorch parity (`>= 0.99999`) |
| Standalone module import isolation | **PASS** | `IMPORT_S=2.311 s`, `TORCH_LOADED=False`, `TRANSFORMERS_LOADED=False`, `ST_LOADED=False` |
| Live `uvicorn` HTTP probe (`EMBEDDING_BACKEND=onnxruntime`, `PORT=8019`, `micro_bs=8`, arena off) | **PASS** | Pre-load `/health` `200` (`61.5 MB` RSS / `80.8 MB` private, `model_loaded: false`); unauth `/embed` `401`; first auth `/embed` (5 texts, lazy load) `200` (`1,312.0 ms`, shape `(5, 384)`, **`min_cos=1.000000`**, **`max_abs_diff=0.000000`**, norms `[1.0, 1.0]`, `187.4 MB` RSS / `192.5 MB` private / `227.9 MB` peak); batch=64 long chunks `200` (`4,945.9 ms`, shape `(64, 384)`, norms `[1.0, 1.0]`, **`192.2 MB` RSS / `197.5 MB` private / `227.9 MB` peak**); validation `[]` & `["   "]` -> `[422, 422]`; secret not leaked in `/health` *(note: total wall-clock first-poll ready in concurrent test run was `21.437 s`, while clean standalone `import main` was `2.311 s`)* |
| Git weight exclusion check | **PASS** | `git check-ignore -v` confirmed `*.onnx` and `model_cache/` are ignored; `0` `.onnx` files exist anywhere inside `services/embedding_service/` |

---

## 4. Linux / Docker Verification & Image Size

| Check | Status | Notes |
| --- | --- | --- |
| Docker CLI availability | **NOT AVAILABLE** | `where.exe docker` exited `1` on this machine. |
| Linux Docker image build | **NOT RUN (BLOCKED)** | Cannot build locally without Docker installed. |
| Linux container image size | **UNMEASURED** | Expected to be far smaller than PyTorch (no CUDA/torch wheels; only `python:3.12-slim` + `requirements-onnx.txt` + `86.2 MB` `model.onnx` + `0.45 MB` `tokenizer.json`), but must be verified with `docker images`. |
| Linux container memory usage (`docker stats` / cgroup peak) | **UNMEASURED** | Windows RSS (`227.9 MB` peak) does **not** prove glibc/Linux container peak RSS under `512 MB` cgroup limit. Must verify directly on Linux before declaring production ready. |

### Commands to Run on a Docker-Capable Machine (Before Production Sign-Off)
```bash
cd services/embedding_service
docker build -t nexadocs-embedding:onnx .
docker images nexadocs-embedding:onnx
docker run --rm -m 512m --cpus=0.25 -p 7860:7860 \
  -e EMBEDDING_SERVICE_SECRET=replace-with-local-test-secret \
  -e PORT=7860 \
  nexadocs-embedding:onnx
# In another shell:
docker stats --no-stream
curl -s http://127.0.0.1:7860/health
```

---

## 5. Render Free Readiness & Operational Caveats

- **Port binding:** `CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-7860} --workers 1"]` — honors Render's injected `PORT` cleanly with `exec` signal forwarding and single worker (never duplicates model memory).
- **Health endpoint:** `GET /health` responds `200` immediately with `EMBEDDING_PRELOAD=false` and exposes only non-sensitive booleans and config metadata.
- **Auth & URL hygiene:** `POST /embed` enforces constant-time Bearer token check (`503` if secret unset, `401` if invalid). Zero hardcoded `localhost` URLs in application runtime config (the internal `HEALTHCHECK` probes the container's own loopback port only).
- **Render Free limitations to expect:**
  1. **Spin-down & cold start:** Sleeps after `15 minutes` idle; wake-up takes `~50–60 s`. Note that Next.js `RemoteFastApiEmbeddingProvider` currently defaults to a `60_000 ms` timeout ([web/src/lib/embeddings/service-client.ts](../../web/src/lib/embeddings/service-client.ts)), so the first request after sleep can occasionally hit timeout and require a retry (or a warm-up `/health` ping).
  2. **Shared ~`0.1` vCPU speed:** Desktop single-thread 64-chunk time was `~4.95 s`; Render Free's fractional CPU may take significantly longer (note Next.js sends batches of up to `32` chunks per request, which cuts per-HTTP-call runtime roughly in half).
  3. **`512 MB` RAM limit:** Must confirm actual Linux cgroup memory usage stays safely below `512 MB` during `batch=32` / `batch=64` load tests.

---

## 6. Remaining Blockers

1. **Linux / Docker verification:** Build and load-test the Docker image under `-m 512m` on a Docker host (or directly on Render Free) and verify image size + Linux peak RSS.
2. **Git push (when you approve):** Commit and push these ONNX backend changes to `origin/main` so Render can build them.
3. **Render Free service creation:** Deploy `services/embedding_service/` with matching `EMBEDDING_SERVICE_SECRET` and probe live HTTPS `/health` + `/embed`.
4. **Vercel + Gemini + Supabase Redirect URL:** Same remaining blockers as [VERCEL_DEPLOYMENT_REPORT.md](VERCEL_DEPLOYMENT_REPORT.md) (`GEMINI_API_KEY`, Vercel import with Root Directory `web`, `EMBEDDING_SERVICE_URL=https://<render-url>`, `NEXT_PUBLIC_APP_URL`, and Supabase `/auth/callback` Redirect URL).
