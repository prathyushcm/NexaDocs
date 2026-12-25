# NexaDocs — Vercel-Only Two-Project Deployment Report

**Date:** 2026-12-25
**Hosting Provider:** **Vercel Only** (zero Render, Hugging Face Spaces, Railway, Fly.io, or external container hosts)
**GitHub Repository:** `https://github.com/prathyushcm/NexaDocs` (`main`)
**Remote Commit on `origin/main`:** `213b3d450e4d45c8c099a4a30fd3f8eb498ba3ac` (`213b3d4` — *Prepare ONNX embedding service for Vercel deployment*, `0	0` divergence)
**Supabase Changes:** None (zero schema, RLS, RPC, URL config, or data changes)
**Paid Plans Purchased:** None
**Legacy Streamlit Fallback:** Preserved intact (`app.py`, `src/`, root `requirements.txt`)

## Overall Status

**`READY TO IMPORT & DEPLOY ON VERCEL`** *(pushed cleanly to `origin/main` at `213b3d4`; awaiting Vercel import/login & production secrets)*

Distinction between deployment stages:
- **Current status:** Both projects are **configured and pushed to `origin/main` (`213b3d4`) for Vercel-only deployment** (`10/10` embedding tests passing, `web/` verified earlier, `0` secrets, `0	0` divergence), **NOT yet deployed** because (1) no Vercel browser session (`DevToolsActivePort` missing) or Vercel CLI login is available and (2) `GEMINI_API_KEY` is still a placeholder locally.
- **Frontend Deployed milestone:** Project A (`web/`) deployed to Vercel with public Supabase env vars (auth, dashboard, documents, settings, public pages work; AI chat/embedding generation wait for Project B + `GEMINI_API_KEY`).
- **Full RAG Production Ready milestone:** Project B (`services/embedding_service`) deployed over HTTPS + Project A connected to Project B + real `GEMINI_API_KEY` + Supabase `/auth/callback` Redirect URL + passing live production smoke tests.

---

## 1. Vercel Python Compatibility Verification (Official 2026 Limits)

| Requirement | Verified Vercel Specification / Local Check | Result |
| --- | --- | --- |
| FastAPI entrypoint detection | `services/embedding_service/main.py` exposes top-level `app = FastAPI(...)`; explicitly declared in `pyproject.toml` (`[tool.vercel] entrypoint = "main:app"`) | **Compatible** |
| Python runtime version | Pinned to `3.12` via `services/embedding_service/.python-version` (Vercel default Python runtime with mature Linux wheels) | **Compatible** |
| ONNX Runtime Linux wheel | CPU `onnxruntime` `manylinux_2_28/2_27_x86_64` wheel (`~17–28 MB` compressed), `tokenizers` (`~2–5 MB`), `numpy` (`~6–15 MB`) | **Compatible** |
| Uncompressed Python bundle limit | **`500 MB`** standard Python limit *(plus Fluid Compute Large Functions beta up to `5 GB`)* | **Fits (~`154 MB` est.)** |
| Measured local transitive deps | `153.94 MB` total (including `onnxruntime` `52.64 MB`, `numpy` `50.71 MB`, `tokenizers` `7.94 MB`, `pydantic*` `9.44 MB`, `fastapi`/`starlette` `2.25 MB`, `hf-xet`/`huggingface-hub` transitive `17.33 MB`) — **leaving `>345 MB` headroom** | **Verified (local)** |
| Model weights & writable `/tmp` | App filesystem is read-only; **`/tmp` provides `500 MB`** ephemeral writable space. `model.onnx` (`86.22 MB`) + `tokenizer.json` (`0.45 MB`) = **`86.67 MB`** (**`>413 MB` `/tmp` headroom**) | **Compatible** |
| Hobby Fluid Compute RAM / CPU | **`2 GB` RAM / `1 vCPU`** *(nearly **`9×` headroom** over measured ONNX FP32 `~228 MB` peak RSS)* | **Fits comfortably** |
| Hobby Fluid Compute duration | **`300 s`** default/max (`vercel.json` pins `maxDuration: 60` on `main.py` to match Next.js caller timeout) | **Compatible** |
| Critical trap eliminated | Old `services/embedding_service/requirements.txt` listed `sentence-transformers>=3.0.0` (multi-GB PyTorch/CUDA). Replaced with `pyproject.toml` (ONNX-only) + `requirements-onnx.txt` + `requirements-pytorch.txt` (local fallback only) | **Fixed locally** |

---

## 2. Two-Project Vercel Configurations

### Project B — Embedding API (`services/embedding_service/`)
- **GitHub Repository:** `prathyushcm/NexaDocs` (`main`)
- **Root Directory:** `services/embedding_service`
- **Runtime / Framework:** Native Vercel Python `3.12` / FastAPI (NOT Docker)
- **Entrypoint:** `main:app` (`[tool.vercel]` in [services/embedding_service/pyproject.toml](../../services/embedding_service/pyproject.toml))
- **Config files added/updated:**
  - [services/embedding_service/pyproject.toml](../../services/embedding_service/pyproject.toml) — canonical ONNX-only deps (`sentence-transformers` isolated in `[project.optional-dependencies].pytorch`) + `[tool.vercel] entrypoint = "main:app"`
  - [services/embedding_service/.python-version](../../services/embedding_service/.python-version) — `3.12`
  - [services/embedding_service/vercel.json](../../services/embedding_service/vercel.json) — `maxDuration: 60` and `excludeFiles` omitting tests, Docker files, `run_local.py`, `README.md`, `requirements-*.txt`, weights, caches, and `.env*`
  - [services/embedding_service/.vercelignore](../../services/embedding_service/.vercelignore) — excludes non-runtime files from Vercel build uploads
  - [services/embedding_service/requirements-pytorch.txt](../../services/embedding_service/requirements-pytorch.txt) — preserved local PyTorch fallback dependencies (legacy ambiguous `requirements.txt` removed)
  - [services/embedding_service/download_onnx_model.py](../../services/embedding_service/download_onnx_model.py) — defaults cache to `/tmp/nexadocs_onnx` when `VERCEL=1`, verifies exact SHA-256 digests against pinned Hugging Face revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, writes atomically, never downloads per request
  - [services/embedding_service/main.py](../../services/embedding_service/main.py) — auto-selects `onnxruntime` when `VERCEL=1` (keeps `sentence_transformers` default locally), exposes `onnx_cache_warm` boolean in `/health`, keeps `/health` and authenticated `POST /embed` (`384`-dim L2-normalized, micro-batch `8`, arena off, single thread, inference lock) intact
  - [services/embedding_service/Dockerfile](../../services/embedding_service/Dockerfile) — updated to copy `requirements-pytorch.txt` so optional local container fallback still works
  - [services/embedding_service/test_service.py](../../services/embedding_service/test_service.py) — expanded to `10` tests covering Vercel defaults, packaging, zero-PyTorch check, SHA-256 guards, and parity

### Project A — NexaDocs Frontend (`web/`)
- **GitHub Repository:** `prathyushcm/NexaDocs` (`main`)
- **Root Directory:** `web`
- **Framework Preset:** Next.js (`web/vercel.json`: `installCommand: "npm ci"`, `buildCommand: "npm run build"`)
- **No source changes required in `web/`:** `RemoteFastApiEmbeddingProvider` already calls `${EMBEDDING_SERVICE_URL}/embed` server-side over HTTPS with `Authorization: Bearer ${EMBEDDING_SERVICE_SECRET}`, `timeoutMs: 60_000`, `maxBatchSize: 32`, `cache: "no-store"`. Zero hardcoded localhost URLs in `web/src/`.

*(Note: Root [README.md](../../README.md) updated only the `services/embedding_service` install command to `requirements-onnx.txt`; the legacy Streamlit root `pip install -r requirements.txt` instruction remains intact.)*

---

## 3. Build, Bundle Size, Memory & Cold-Start Results

| Metric | Local Windows Measurement (Verified) | Live Vercel Linux Measurement |
| --- | --- | --- |
| Embedding service `py_compile` | **PASS** (`exit 0`) | Not run (not deployed) |
| `pytest` (pre-push rerun) | **`10/10` passed** (`3.54 s`, `configfile: pyproject.toml`) | Not run |
| Push & remote sync (`origin/main`) | **PASS** — `106e613..213b3d4`, `11 files changed, 155 insertions(+), 57 deletions(-)` (pure `R100` rename `requirements.txt -> requirements-pytorch.txt`), `FORBIDDEN_STAGED_FILES=0`, `STAGED_SECRET_REGEX_HITS=0`, `git diff --cached --check` exit `0`, `0	0` divergence | Verified via `git ls-remote origin refs/heads/main` (`213b3d450e4d45c8c099a4a30fd3f8eb498ba3ac`) |
| `pyproject.toml` & `vercel.json` parse check | **PASS** (`main:app`, zero PyTorch/ST deps) | Not run |
| `git diff --check` | **PASS** (`exit 0`) | — |
| Python function bundle size | **`~153.94 MB`** uncompressed transitive packages (no model weights bundled) | **UNMEASURED** (pending Vercel build log) |
| Memory usage (ONNX FP32, `micro_bs=8`, arena off) | Pre-load `61.5 MB` RSS / `80.8 MB` priv; after 64 chunks **`192.2 MB` RSS / `197.5 MB` priv / `227.9 MB` peak** | **UNMEASURED** (Vercel Hobby grants `2 GB` RAM) |
| Cold-start duration | `import main` `2.311 s`, ONNX load `~0.6 s` (local disk) | **UNMEASURED** (first cold invocation adds ~`2–5 s` HTTPS download of `86.7 MB` into `/tmp/nexadocs_onnx`; warm invocations reuse module singleton) |
| Frontend (`web/`) baseline (commit `37c788b`) | `tsc` exit `0`, `eslint` exit `0`, `24/24` tests, `next build` `34` routes + `/_not-found` | Not run (not deployed) |

---

## 4. Actual Deployment URLs

- **Project B (Embedding API — `services/embedding_service`):** **Not deployed yet** (no URL).
- **Project A (Frontend — `web`):** **Not deployed yet** (no URL).

---

## 5. Environment Variables (Names Only — Zero Secret Values)

### Project B (`services/embedding_service` — Embedding API)
| Variable | Required | Local Status | Notes |
| --- | --- | --- | --- |
| `EMBEDDING_BACKEND` | Recommended | Configured (`onnxruntime` auto-selected when `VERCEL=1`) | Set explicitly to `onnxruntime` |
| `EMBEDDING_SERVICE_SECRET` | **Yes** | Present locally (non-placeholder) | Must match Project A exactly |
| `EMBEDDING_MODEL_CACHE_DIR` | Optional | Auto-defaults to `/tmp/nexadocs_onnx` on Vercel | Writable ephemeral `/tmp` |
| `EMBEDDING_MICRO_BATCH_SIZE` | Optional | Default `8` | Bounds activation RAM |
| `EMBEDDING_ORT_ENABLE_ARENA` | Optional | Default `false` | Saves `~21 MB` RSS / `~29 MB` private |
| `EMBEDDING_INTRA_OP_THREADS` / `EMBEDDING_INTER_OP_THREADS` | Optional | Default `1` / `1` | Safe CPU threading |
| `EMBEDDING_PRELOAD` | Optional | Default `false` | Fast `/health` cold response |

### Project A (`web` — Frontend)
| Variable | Required | Local Status | Notes |
| --- | --- | --- | --- |
| `NEXT_PUBLIC_SUPABASE_URL` | **Yes** | Present locally (non-localhost) | Existing Supabase project |
| `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | **Yes** | Present locally | Publishable/anon key ONLY (never `service_role` / `sb_secret_`) |
| `NEXT_PUBLIC_SUPABASE_STORAGE_BUCKET` | **Yes** | Present locally | `nexadocs-files` |
| `NEXT_PUBLIC_APP_URL` | **Yes** | **Localhost locally** | Set to Project A's actual `https://<frontend>.vercel.app` |
| `EMBEDDING_SERVICE_URL` | **Yes (RAG)** | **Localhost locally** | Set to Project B's actual `https://<embedding>.vercel.app` |
| `EMBEDDING_SERVICE_SECRET` | **Yes (RAG)** | Present locally | Identical to Project B |
| `GEMINI_API_KEY` | **Yes (LLM/Eval)** | **Placeholder locally** | Real Google AI Studio free-tier key (server-only) |
| `GEMINI_MODEL`, `GEMINI_TIMEOUT_SECONDS`, `GEMINI_MAX_OUTPUT_TOKENS`, `LLM_TEMPERATURE` | Optional | Present locally | Free-tier Flash allowlist defaults |
| `MAX_FILE_SIZE_MB`, `CHUNK_SIZE`, `CHUNK_OVERLAP`, `TOP_K`, `MIN_SIMILARITY_SCORE`, `NEXT_PUBLIC_PRIVACY_POLICY_VERSION` | Optional | Present locally | Defaults apply if omitted |
| `SUPPORT_EMAIL`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_USE_TLS` | Optional | Core SMTP/recipient **missing locally** | Needed only for live Support email delivery |

---

## 6. Production Test Results

- **Embedding API live tests (`/health`, `401`, single/batch, `384`-dim, L2 norm, memory, cold-start, caching):** **NOT RUN (BLOCKED — Project B not yet deployed)**.
- **Frontend live tests (homepage, auth, dashboard, documents, RAG chat, Gemini, citations, follow-ups, evaluation, settings, security, responsive, HTTPS call to Project B):** **NOT RUN (BLOCKED — Project A not yet deployed)**.

---

## 7. Exact Steps to Deploy Both Projects on Vercel (Dashboard Workflow)

1. **~~Commit & push pending Vercel Python packaging changes~~ — DONE (`213b3d450e4d45c8c099a4a30fd3f8eb498ba3ac`).**
2. **Create Project B (Embedding API) first** at `https://vercel.com/new`:
   - Import `prathyushcm/NexaDocs` (`main`).
   - Project name suggestion: `nexadocs-embedding-api`.
   - **Root Directory:** `services/embedding_service` *(leave Framework Preset auto-detected as FastAPI / Python)*.
   - Add private Environment Variables: `EMBEDDING_BACKEND=onnxruntime` and `EMBEDDING_SERVICE_SECRET` (same strong 32-byte secret you will add to Project A).
   - Deploy. Inspect build logs (confirm `onnxruntime` + `tokenizers` install cleanly, **zero `torch`**, bundle `< 500 MB`).
   - Probe `GET https://<embedding-domain>.vercel.app/health` (`200`, `backend: "onnxruntime"`, `auth_configured: true`) and an authenticated `POST /embed` (`384`-dim L2-normalized vectors). Record the exact HTTPS URL.
3. **Create Project A (Frontend) second** at `https://vercel.com/new`:
   - Import the same `prathyushcm/NexaDocs` (`main`).
   - Project name suggestion: `nexadocs-web`.
   - **Root Directory:** `web` (Framework Preset: **Next.js**).
   - Add all Environment Variables from Section 5 (`EMBEDDING_SERVICE_URL=https://<embedding-domain>.vercel.app`, matching `EMBEDDING_SERVICE_SECRET`, real `GEMINI_API_KEY`, Supabase public vars, `NEXT_PUBLIC_APP_URL=https://<frontend-domain>.vercel.app`).
   - Deploy Preview first, verify build logs, then promote to Production.
4. **Update Supabase Auth URL Configuration** (Dashboard → Authentication → URL Configuration):
   - Keep `http://localhost:3000/auth/callback`.
   - Add `https://<frontend-domain>.vercel.app/auth/callback`.
   - Set Site URL to `https://<frontend-domain>.vercel.app`.
5. **Run Step 6 production smoke tests** (including confirming Project A calls Project B over HTTPS for query/document embeddings, Gemini responses, citations, evaluation, and 2-account RLS isolation).

*(Alternatively, enable Chrome remote debugging at `chrome://inspect/#remote-debugging` with Vercel signed in and reply so I can drive the Vercel dashboard directly.)*

---

## 8. Remaining Blockers

1. **Vercel authentication / import:** `vercel` CLI absent/unauthenticated and Chrome remote debugging unavailable (`DevToolsActivePort` missing).
2. **Real `GEMINI_API_KEY`** (Google AI Studio free tier) required privately in Project A.
3. **Live Vercel Linux verification** of Project B bundle size, cold-start `/tmp` download duration, memory, and `/embed` latency.
4. **Supabase Redirect URL update** after Project A's production URL exists.
5. **Optional SMTP secrets** if live Support email delivery is desired.
