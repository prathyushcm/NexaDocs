# Testing & Verification Status

This page separates **directly verified local checks**, **directly observed live checks**, and **user-reported / pending full-stack production checks**.

## 1. Test Commands

```powershell
# Frontend (Project A — web/)
web\node_modules\.bin\tsc.cmd --noEmit -p web\tsconfig.json
npm --prefix web run lint
npm --prefix web test
npm --prefix web run build

# Embedding API (Project B — services/embedding_service/)
py -3.14 -m py_compile services/embedding_service/main.py services/embedding_service/download_onnx_model.py services/embedding_service/test_service.py
py -3.14 -m pytest services/embedding_service/test_service.py -v

# Legacy Python / Streamlit fallback regression suite
py -3.14 -m pytest -v
```

## 2. Verified Results Matrix

| Layer / Check | Status | Evidence |
| --- | --- | --- |
| TypeScript (`tsc --noEmit -p web/tsconfig.json`) | **PASS** | `exit 0` (executed in final release audit) |
| ESLint (`npm --prefix web run lint`) | **PASS** | `exit 0` (`0` errors / warnings) |
| Node tests (`npm --prefix web test`) | **PASS** | **`24/24` passed** (`nexadocs.test.ts`, `integration.test.ts`, `phase2.test.ts`) |
| Next.js production build (`npm --prefix web run build`) | **PASS** | `Next.js 16.5.3` Turbopack, `34` routes + `/_not-found` |
| Embedding service `py_compile` + config check | **PASS** | `exit 0`; `pyproject.toml` (`main:app`, zero PyTorch/ST in main deps) & `vercel.json` valid |
| Embedding service `pytest` | **PASS** | **`10/10` passed** (default backend, Vercel `/tmp` & ONNX defaults, `401`/`422`/`429`/`503`, SHA-256/HTTPS guards, single & batch `18 > 8` inference, PyTorch cosine parity `>= 0.99999`) |
| Local live `uvicorn` ONNX FP32 probe | **PASS** | Pre-load `61.5 MB` RSS; batch=64 `192.2 MB` RSS / `197.5 MB` private / `227.9 MB` peak; `min_cos = 1.000000`, `max_abs_diff = 0.000000` (see [reports/ONNX_BENCHMARK_REPORT.md](reports/ONNX_BENCHMARK_REPORT.md)) |
| Full Python fallback `pytest -v` (prior release run) | **80 passed / 3 failed (isolated 8/8 passed)** | Multi-module Windows Python 3.14 collection hit intermittent `faiss/swigfaiss.py` `0xc0000008`; running `test_rag_pipeline.py`, `test_retrieval.py`, and `test_service.py` isolated passed `8/8` |
| Live `GET https://nexa-docs-seven.vercel.app/health` | **PASS (directly observed)** | HTTP `200` (`607.8 ms`), `backend: "onnxruntime"`, `dimension: 384`, `auth_configured: true`, `micro_batch_size: 8` |
| Live unauthenticated `POST https://nexa-docs-seven.vercel.app/embed` | **PASS (directly observed)** | HTTP `401` (`600.4 ms`), `{"detail":"Missing bearer authorization."}` |
| Live authenticated `POST https://nexa-docs-seven.vercel.app/embed` | **Reported passing by owner** | Verified privately by owner using `EMBEDDING_SERVICE_SECRET` (not echoed/logged into this session) |
| Full live E2E on `https://rag-nexadocs.vercel.app/` | **Pending independent check** | Multi-account RLS, live Gemini streaming chat, citations, follow-ups, evaluation, and SMTP support delivery should be smoke-tested after final env confirmation |
| Local Docker Linux container test | **Not run** | Docker CLI is not installed on the local Windows machine |

For archived localhost Playwright and Supabase connectivity logs, see [reports/LOCALHOST_VERIFICATION_REPORT.md](reports/LOCALHOST_VERIFICATION_REPORT.md).
