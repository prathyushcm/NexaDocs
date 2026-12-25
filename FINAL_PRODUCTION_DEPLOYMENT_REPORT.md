# NexaDocs — Final Production Deployment Report

**Date:** 2026-12-25
**Repository:** `https://github.com/prathyushcm/NexaDocs` (`D:\Projects\document-qa-assistant`, branch `main`, uncommitted)
**Legacy Fallback:** Original Python/Streamlit app (`app.py`, `src/`) preserved intact.

> **Why I did NOT commit, push, or deploy:**
> Per your deployment authorization rules (*"If a required secret or account authorization is missing, stop at that specific step"* and *"Never deploy the embedding service using localhost in production"*), deployment was halted cleanly at the external-prerequisite boundary because:
> 1. `GEMINI_API_KEY` in `web/.env.local` is still a placeholder.
> 2. No remote HTTPS host for `services/embedding_service/` exists yet (Vercel cannot reach `http://127.0.0.1:8001`).
> 3. CLI tools `vercel`, `gh`, `docker`, `hf`, and `huggingface-cli` are not installed on this machine (only `git` is installed).
> 4. Root `.env.example` shows `D .env.example` (pre-existing local deletion left untouched).

---

## A. Architecture

| Layer | Production Target | Current Local Status |
| --- | --- | --- |
| **Frontend & API Routes** | Vercel (`Root Directory: web`, Next.js `16.5.3` App Router, Node `>=20`, `maxDuration = 60` on chat/process/evaluate) | Running locally at `http://localhost:3000` (`next dev`, `34` routes + `/_not-found` built cleanly) |
| **Database & Auth** | Existing Supabase PostgreSQL (`pgvector`, `match_document_chunks` RPC, `FORCE RLS`) & Auth (`@supabase/ssr` cookies) | **Live connected** (`supabaseConfigured: true`) |
| **Private File Storage** | Existing private Supabase bucket `nexadocs-files` (`<user_id>/<unique_filename>`, short-lived signed URLs) | Configured (bucket exact match) |
| **Embeddings (384-dim)** | `services/embedding_service/` (`all-MiniLM-L6-v2`, L2-normalized, Bearer auth) hosted externally via HTTPS | **Live locally** at `http://127.0.0.1:8001` (`model_loaded: true`, **~1.32 GB** private RAM) |
| **LLM Inference** | Google Gemini API Free Tier (`@google/genai`, `vertexai: false`, Flash allowlist, server-only) | **Code hardened; key still placeholder** (`geminiConfigured: false`) |
| **Support Email** | Optional server-side SMTP (`nodemailer`, port `465` SSL / `587` STARTTLS, recipient hidden from UI) | Optional / blank (`supportEmailAvailable: false`; tickets still save) |

### Free-Tier Embedding Hosting Evaluation (Verified 2026 Terms & Actual RAM Measurement)
Measured live against PID `24572` (`all-MiniLM-L6-v2` loaded, CPU-only PyTorch): **`1,319.6 MB` private committed RAM (~1.32 GB)**.

| Provider | Free Resources | Sleep / Cold Start | Card / Eligibility | Verdict |
| --- | --- | --- | --- | --- |
| **Hugging Face Spaces (CPU Basic)** | 2 vCPU, **16 GB RAM**, 50 GB ephemeral disk | Sleeps on inactivity (~30–60s cold start) | `$0/hr`; active Docker/Gradio Space creation depends on account standing or PRO (`$9/mo`) | **Best free RAM fit** if available on your HF account |
| **Render Free Web Service** | Shared CPU, **512 MB RAM** | Sleeps after 15 min (~30–60s cold start) | No credit card required | **Likely to OOM** at ~1.32 GB private RAM |
| **Koyeb Free Web Service** | 0.1 vCPU, **512 MB RAM** | Sleeps after 1 hr | Card/plan restrictions apply | **Likely to OOM** & restricted |
| **HF Inference Router API** | Serverless HTTP | Minimal | Free accounts get **`$0.00`** credits (`HTTP 402`) | **Requires paid credits/PRO** |

*(No paid plan, GPU, or paid credits were activated.)*

---

## B. Implemented Features & Final Hardening Added in This Session
- **Gemini integration & RAG prompt hardening:**
  - `web/src/lib/llm/gemini.ts`: Added `withSingleTransientRetry()` (1 jittered retry on transient `500`/`502`/`503`/`504`/timeout/network errors; **never** retries `401`/`403`/`404`/`429`), key redaction, `GEMINI_TIMEOUT_SECONDS` (`httpOptions.timeout`), `vertexai: false`, strict free-tier Flash allowlist (`gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3.6-flash`, `gemini-3.8-flash`), placeholder detection.
  - `web/src/lib/llm/prompt-templates.ts`: Enhanced `SYSTEM_PROMPT` and `buildRagPrompt()` with 6 grounding/citation rules (inline `[Source N: filename, p.X]`, explicit refusal when absent, passive-data framing) plus bounded `<conversation_history>` (last 6 turns, 600 chars max each).
  - `web/src/app/api/chat/route.ts`: Loads last 6 owned messages from `chat_messages` (`user_id` + `conversation_id` scoped) for follow-up context; abort-safe streaming; DB insert/touch error checks; `export const maxDuration = 60`.
- **Vercel & embedding deployment prep:**
  - Added `web/vercel.json` (`framework: "nextjs"`, `installCommand: "npm ci"`, `buildCommand: "npm run build"`).
  - Added `"engines": { "node": ">=20.0.0" }` in `web/package.json`.
  - Added `export const maxDuration = 60` in `web/src/app/api/documents/[id]/process/route.ts` and `web/src/app/api/evaluate/route.ts`.
  - Updated `services/embedding_service/README.md` with measured `1.32 GB` RAM footprint and exact Hugging Face Spaces Docker YAML steps (`sdk: docker`, `app_port: 7860`).
- **Previously completed & preserved:** Auth/proxy/cookie propagation, React `cache` memoization, `next/script` theme init, documents upload/cancel-cleanup/re-index backup-restore/download/delete, Knowledge Base chunk inspection, Evaluation 3 modes + 4 charts + P/R/F1/Accuracy/Confusion Matrix + existing document selector, 5-tab Settings redesign, explicit-consent `POST /api/policies/accept`, non-executing Account Deletion preview, Privacy/Terms/Help/FAQ/Contact pages, CSRF origin guards, security headers, loading skeletons, and intact legacy Streamlit app.

---

## C. Live Integrations Status

| Integration | Status | Notes |
| --- | --- | --- |
| Supabase Auth & PostgreSQL | **PASS (local)** | `/auth/v1/health` `200`, `/auth/v1/settings` `200`; anon RLS returns `0` rows on `profiles`/`documents`/`chat_conversations` and `401` on `document_chunks`; user confirmed login works. |
| Supabase Storage (`nexadocs-files`) | **PASS (config)** / **BLOCKED (live authenticated check)** | Exact bucket match verified; signed URLs & ownership guards audited and unit-tested. Live existing 2-page doc check requires private browser session. |
| FastAPI Embedding Service | **PASS (local)** / **BLOCKED (remote prod)** | Live at `http://127.0.0.1:8001` (`all-MiniLM-L6-v2`, `384`-dim, L2 norm `1.0`, semantic ordering OK, verified end-to-end from Node TypeScript client). Not yet deployed remotely for Vercel. |
| Google Gemini API | **BLOCKED** | `GEMINI_API_KEY` in `web/.env.local` is still a placeholder (`geminiConfigured: false`). Never faked. |
| Support Email (SMTP) | **NOT CONFIGURED (optional)** | `supportEmailAvailable: false`. Tickets persist in `support_tickets`; UI honestly reports email delivery unavailable. |

---

## D. Testing Results

| Check | Status | Actual Result |
| --- | --- | --- |
| TypeScript (`tsc --noEmit`) | **PASS** | `exit 0` |
| ESLint (`npm --prefix web run lint`) | **PASS** | `exit 0` (`0` errors, `0` warnings) |
| Node unit + integration + Phase 2 tests (`npm --prefix web test`) | **PASS** | **`24 passed, 0 failed, 0 skipped`** (incl. new `<conversation_history>` test; benign `MODULE_TYPELESS_PACKAGE_JSON` warning) |
| Next.js production build (`npm --prefix web run build`) | **PASS** | `exit 0` (`34` routes + `/_not-found` compiled cleanly) |
| `web/vercel.json` syntax check | **PASS** | Valid JSON |
| Secret scan (`93` files) & `git diff --check` | **PASS** | `SECRET_SCAN_HITS=0`, `exit 0` |
| Live FastAPI Embedding (`127.0.0.1:8001`) + TS client | **PASS** | `200`/`401`/`422`, `384`-dim, L2 norm `1.0`, cosine `0.4675 > 0.0151` |
| Live Playwright sweep (`http://localhost:3000`) | **PASS** | 12/12 public `200`, 6/6 protected redirects, API `401`/`403` guards, `0` overflows, `0` console/page errors |
| FastAPI pytest (`services/embedding_service/test_service.py`) | **PASS** | `5/5` passed (earlier run; `main.py` unchanged since) |
| Legacy FAISS isolated (`test_rag_pipeline.py`, `test_retrieval.py`) | **PASS** | `3/3` passed (`exit 0`) |
| `faiss` + `torch` import-order diagnostic | **PASS** | Both `faiss, numpy, torch` and `torch, numpy, faiss` succeed (`faiss 1.16.1`, `torch 2.14.0+cpu`). Confirms the intermittent `0xc0000008` (`STATUS_INVALID_HANDLE`) occurs only occasionally inside the full multi-module pytest process on Windows (passed `83/83` in `task-1956`, failed `3/83` in `task-2206`), not from a library incompatibility. |
| Live Gemini generation & ground-truth evaluation | **BLOCKED** | `GEMINI_API_KEY` is still a placeholder. |
| Live authenticated 2-page doc RAG / Evaluation / 5-tab Settings check | **BLOCKED** | Chrome remote debugging unavailable (`DevToolsActivePort` missing). |
| Two-user live RLS isolation test | **NOT RUN** | Requires a second approved test account. |
| Live SMTP delivery | **NOT RUN** | Optional SMTP vars intentionally blank. |
| Production URL verification | **NOT RUN** | Deployment blocked until prerequisites below are supplied. |

---

## E. Deployment Status

- **GitHub push:** **NOT PERFORMED** (uncommitted local changes kept safe; waiting for `GEMINI_API_KEY` + remote embedding host + review of `D .env.example`).
- **Vercel deployment:** **NOT PERFORMED** (`vercel` CLI not installed; `GEMINI_API_KEY` and remote `EMBEDDING_SERVICE_URL` not yet configured).
- **Production health check:** **NOT RUN** (no live Vercel URL exists yet).
- **Ready artifacts:** `web/vercel.json`, `web/package.json` (`engines.node >=20`), `web/.env.example`, `services/embedding_service/Dockerfile`, `services/embedding_service/README.md`, and `34`-route passing `next build`.

---

## F. Security Summary
- **Server-only secrets:** Zero `NEXT_PUBLIC_` leaks for Gemini, SMTP, embedding secret, or privileged keys.
- **Key guard:** `getPublicSupabaseConfig()` rejects `service_role` JWTs and `sb_secret_` keys; `isGeminiConfigured()` and `isEmbeddingServiceConfigured()` reject placeholders.
- **Authorization & privacy:** Server-side `supabase.auth.getUser()` on every protected page/API; per-request `React.cache`; `assertOwnedStoragePath()`; `verifySameOrigin()` CSRF checks across `auth/signout` and all mutation APIs; security headers (`nosniff`, `DENY`, `strict-origin-when-cross-origin`, `Permissions-Policy`); redacted PG/Gemini/SMTP logs; `<untrusted_document_context>` + `<conversation_history>` passive framing.
- **Remaining security check:** Execute one live two-user RLS isolation test once deployed.

---

## G. Remaining Manual Actions (Exact Shortest Path to Production)

1. **Add `GEMINI_API_KEY` locally** in `web/.env.local` (Google AI Studio free-tier key; never paste into chat), then ask a question and a follow-up in `http://localhost:3000/chat` against your existing 2-page document to verify live grounded answers + citations + unsupported-question refusal.
2. **Deploy `services/embedding_service/`** to **Hugging Face Spaces (CPU Basic, 16 GB RAM)** if free-eligible on your account using `Dockerfile`, `main.py`, `requirements.txt`, and the YAML header in `services/embedding_service/README.md`. Set Space Secret `EMBEDDING_SERVICE_SECRET` (random 32-byte value). Record the HTTPS Space URL.
3. **Check `git status` (including `D .env.example`), commit, and push `main` to GitHub:**
   ```powershell
   git status
   # Restore root .env.example if deleted unintentionally: git checkout -- .env.example
   git add README.md app.py src/ui/pages_info.py web services *.md
   git commit -m "feat: complete Next.js migration, Phase 2 evaluation/settings, and embedding service"
   git push origin main
   ```
4. **Deploy `web/` on Vercel** (connect `prathyushcm/NexaDocs`, set **Root Directory** to `web`, Framework **Next.js**), and set these **Environment Variable names** in **Vercel → Project Settings → Environment Variables**:
   - Public: `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`, `NEXT_PUBLIC_SUPABASE_STORAGE_BUCKET` (`nexadocs-files`), `NEXT_PUBLIC_APP_URL` (`https://<your-vercel-domain>`), `NEXT_PUBLIC_PRIVACY_POLICY_VERSION` (`1.0.0`)
   - Server-only: `GEMINI_API_KEY`, `GEMINI_MODEL` (`gemini-3.5-flash-lite`), `GEMINI_TIMEOUT_SECONDS` (`60`), `GEMINI_MAX_OUTPUT_TOKENS` (`1024`), `LLM_TEMPERATURE` (`0.1`), `EMBEDDING_SERVICE_URL` (`https://<your-hf-space>`), `EMBEDDING_SERVICE_SECRET` (matching Space secret)
   - Optional SMTP: `SUPPORT_EMAIL`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_USE_TLS`
5. **Update Supabase Auth URLs** (**Authentication → URL Configuration**): add `https://<your-vercel-domain>/auth/callback` to **Redirect URLs** (keep localhost & legacy Streamlit URLs intact).
6. **Run final live production smoke test:** `GET https://<your-vercel-domain>/api/health` (all required booleans `true`), sign in, confirm existing 2-page doc in `/evaluation`, run ground-truth evaluation + verify 4 charts, ask grounded + follow-up + unsupported questions in `/chat`, check `/settings`, and verify User B cannot access User A's document.

---

## H. Future Improvements (Optional — Not Launch Blockers)
- Shared Redis/Upstash rate limiting across multi-instance Vercel invocations.
- Privileged Edge Function / admin endpoint if self-service account deletion is wanted later.
- Set `turbopack.root` in `web/next.config.ts` to silence the parent `package-lock.json` notice; add `"type": "module"` check to eliminate Node's `MODULE_TYPELESS_PACKAGE_JSON` warning.
- Update `test_supabase.py::test_supabase_connection` to assert instead of returning a tuple.
- Investigate quantized ONNX embedding port only if you later need to fit inside a 512 MB RAM host.

---

## I. Final Launch Status

**BLOCKED — ACTION REQUIRED**

All code, prompt/retry hardening, follow-up conversation context, Evaluation modes & 4 charts, 5-tab Settings, security/CSRF guards, Vercel config (`web/vercel.json`, `maxDuration = 60`), local live FastAPI `all-MiniLM-L6-v2` (384-dim) verification, `24/24` Node tests, `34`-route `next build`, Playwright sweep, and `0`-hit secret scan are **complete and passing locally**. Production deployment is honestly marked **BLOCKED — ACTION REQUIRED** strictly because `GEMINI_API_KEY` is still a placeholder, `services/embedding_service/` needs a remote HTTPS host (>= 2 GB RAM; measured ~1.32 GB locally), `vercel`/`gh`/`docker`/`hf` CLIs are not installed here, and no live production URL exists to verify yet.
