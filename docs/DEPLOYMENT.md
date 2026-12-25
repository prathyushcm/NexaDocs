# Vercel-Only Deployment Guide

NexaDocs is deployed as **two independent Vercel projects** built from the same GitHub repository (`https://github.com/prathyushcm/NexaDocs`, branch `main`), reusing an existing **Supabase** project and **Google Gemini API (Free Tier)**.

| Project | Root Directory | Framework / Runtime | Production URL |
| --- | --- | --- | --- |
| **Project A (Frontend)** | `web` | Next.js `16.5.3` (Node.js) | [https://rag-nexadocs.vercel.app/](https://rag-nexadocs.vercel.app/) |
| **Project B (Embedding API)** | `services/embedding_service` | Vercel Python `3.12` (FastAPI + ONNX FP32) | `https://nexa-docs-seven.vercel.app/` |

> **Why Vercel Hobby Fluid Compute works:** Official 2026 Vercel Hobby Fluid Compute provides `2 GB` RAM / `1 vCPU` / `300 s` max duration, `500 MB` standard uncompressed Python bundle limit, and `500 MB` writable ephemeral `/tmp`. See [EMBEDDING_SERVICE.md](EMBEDDING_SERVICE.md) for measured memory & package footprints.

---

## 1. Deploy Project B First (`services/embedding_service`)

1. Open `https://vercel.com/new` and import `prathyushcm/NexaDocs` (`main`).
2. Set **Root Directory** to `services/embedding_service`.
3. Confirm Vercel detects FastAPI via [../services/embedding_service/pyproject.toml](../services/embedding_service/pyproject.toml) (`[tool.vercel] entrypoint = "main:app"`) and Python `3.12` via `.python-version`.
4. Do **not** add a `requirements.txt` containing `sentence-transformers` or `torch` in this directory (it is intentionally kept in `requirements-pytorch.txt` for local fallback only).
5. Configure environment variables privately in Vercel:
   - `EMBEDDING_BACKEND=onnxruntime`
   - `EMBEDDING_SERVICE_SECRET=<strong random 32-byte value>`
   - Optional tuning: `EMBEDDING_MICRO_BATCH_SIZE=8`, `EMBEDDING_ORT_ENABLE_ARENA=false`, `EMBEDDING_PRELOAD=false`
6. Deploy. Verify:
   - `GET https://<project-b-domain>/health` returns HTTP `200` with `"backend": "onnxruntime"`, `"dimension": 384`, `"auth_configured": true`.
   - Unauthenticated `POST https://<project-b-domain>/embed` returns HTTP `401`.
   - Authenticated `POST https://<project-b-domain>/embed` returns HTTP `200` with L2-normalized `384`-dim vectors (never share the secret in chat or logs).

## 2. Deploy Project A Second (`web`)

1. Import the same `prathyushcm/NexaDocs` (`main`) repository on Vercel.
2. Set **Root Directory** to `web`.
3. Confirm [../web/vercel.json](../web/vercel.json) settings: Framework Preset `nextjs`, Install Command `npm ci`, Build Command `npm run build`.
4. Configure environment variables privately (see [ENVIRONMENT_VARIABLES.md](ENVIRONMENT_VARIABLES.md)):
   - `NEXT_PUBLIC_SUPABASE_URL`
   - `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` *(publishable/anon key ONLY)*
   - `NEXT_PUBLIC_SUPABASE_STORAGE_BUCKET=nexadocs-files`
   - `NEXT_PUBLIC_APP_URL=https://rag-nexadocs.vercel.app`
   - `EMBEDDING_SERVICE_URL=https://nexa-docs-seven.vercel.app`
   - `EMBEDDING_SERVICE_SECRET=<identical value configured on Project B>`
   - `GEMINI_API_KEY=<Google AI Studio free-tier key>`
   - Optional: `GEMINI_MODEL`, ingestion defaults, `SUPPORT_EMAIL` & `SMTP_*`
5. Deploy a Preview first, inspect build logs, then promote to Production.

## 3. Configure Supabase Auth URLs

In **Supabase Dashboard → Authentication → URL Configuration**:
- **Site URL:** `https://rag-nexadocs.vercel.app`
- **Redirect URLs:** Keep `http://localhost:3000/auth/callback` and add `https://rag-nexadocs.vercel.app/auth/callback` (plus your Vercel Preview URL pattern if testing previews).

`web/src/app/auth/callback/route.ts` handles both PKCE (`?code=`) and token-hash (`?token_hash=&type=signup|email|recovery`) flows and strips tokens immediately on redirect.

## 4. Redeployment & Rollback Notes
- Pushing to `main` triggers automatic rebuilds for both Vercel projects unless path-filtered via Vercel Ignored Build Step settings.
- Neither project modifies Supabase schema, RLS policies, RPCs, or existing documents during deployment.
- Keep `app.py`, `src/`, and root `requirements.txt` intact if you ever want to run the local Streamlit fallback.
