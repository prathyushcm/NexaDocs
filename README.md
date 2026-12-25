# NexaDocs

> **Your documents. Your knowledge. Intelligently connected.**

A multi-user **Document Question Answering (RAG) Workspace** built with **Next.js (App Router), React, TypeScript, Tailwind CSS**, and **Vercel**, reusing the existing **Supabase (Auth, PostgreSQL, `pgvector`, private Storage)** project and **Google Gemini API (Free Tier)**, paired with a configurable Python FastAPI microservice for 384-dimensional `all-MiniLM-L6-v2` embeddings.

> **Pre-Launch Status:** Local application code, unit tests, mocked integration tests, build, security checks, and browser E2E checks are implemented inside [`web/`](web/) and [`services/embedding_service/`](services/embedding_service/). See [`FINAL_LOCALHOST_VERIFICATION_REPORT.md`](FINAL_LOCALHOST_VERIFICATION_REPORT.md) and [`FINAL_PRODUCTION_DEPLOYMENT_REPORT.md`](FINAL_PRODUCTION_DEPLOYMENT_REPORT.md) for the latest verification results, remaining prerequisites, and deployment blockers. The original Python/Streamlit application remains intact in the repository root as a fallback.

---

## Project Overview

Working across long PDFs, manuals, research papers, and notes with basic keyword search makes finding accurate answers slow, while ungrounded chatbots can invent facts. **NexaDocs** indexes each user's private PDF and TXT documents as 384-dimensional semantic vectors in Supabase PostgreSQL (`pgvector`), retrieves the most relevant passages strictly scoped to the authenticated user via Row Level Security (`FORCE ROW LEVEL SECURITY`), and generates source-cited answers with document names, page numbers, similarity scores, and expandable excerpts.

---

## Features

- **Supabase Authentication & Sessions** — Registration, email confirmation (`/auth/callback`), sign in, token refresh (`src/proxy.ts`), CSRF-safe POST sign out (`/auth/signout`), and password recovery using HTTP-only cookie sessions (`@supabase/ssr`).
- **Strict Multi-User Isolation** — Per-user JWT scoping across PostgreSQL tables, `match_document_chunks` RPC, and private Storage paths (`<user_id>/<unique_filename>`).
- **Document Upload & Vault** — Drag-and-drop PDF/TXT upload (up to 50 MB via direct signed upload URLs), extension and magic-byte validation, SHA-256 deduplication, cancellation cleanup, safe re-indexing with backup/restore on transient DB errors, and processing stage tracking (`document_processing_jobs`).
- **RAG Pipeline & Citations** — Text extraction (`unpdf` + UTF-8/Latin-1 TXT), NFKC cleaning, overlapping chunking (`650` chars / `120` overlap default), 384-dim cosine similarity search (`pgvector`), `<untrusted_document_context>` prompt framing, and Google Gemini Free Tier NDJSON streaming responses with Stop/Abort support.
- **Chat Conversations & History** — Persistent multi-turn workspace backed by `chat_conversations` and `chat_messages`, document filtering, New Chat, and conversation deletion.
- **Knowledge Base & Evaluation** — Search, filter, chunk preview, 12-question evaluation benchmark (Hit Rate, Keyword Coverage, Token F1, Grounding Score), JSON export, and saved `evaluation_runs`.
- **Support, Legal & Themes** — Contact & Support tickets (`support_tickets` minimal returning, honeypot, rate limiting, and server-side SMTP delivery with the recipient address hidden from UI), Help Center, FAQ, versioned Privacy Policy, Terms of Service, Data Deletion lifecycle page, and Dark/Light luxury gold theme.
- **Honest Limitations** — Self-service full Supabase Auth account deletion is **not implemented** (requires an approved privileged server-side endpoint holding `service_role`).

---

## Technology Stack

| Layer | Next.js Application (`web/` — Vercel) | Legacy Fallback (Repository Root) |
| --- | --- | --- |
| **Frontend** | Next.js 16 (App Router), React 19, TypeScript 5, Tailwind CSS v4 | Python + Streamlit (`app.py`) |
| **Backend / API** | Next.js Route Handlers (Node.js runtime) | Python modules (`src/`) |
| **Authentication** | Supabase Auth (`@supabase/ssr` cookie sessions) | Supabase Auth / SQLite `scrypt` fallback |
| **Database & Vectors** | Existing Supabase PostgreSQL + `pgvector` (384-dim) | Supabase `pgvector` / local `faiss-cpu` |
| **File Storage** | Existing private Supabase Storage bucket (`nexadocs-files`) | Supabase Storage / local per-user folders |
| **Embeddings** | `services/embedding_service/` (FastAPI, `all-MiniLM-L6-v2`, 384-dim) | `sentence-transformers` (PyTorch, local) |
| **LLM Inference** | Google Gemini API (Free Tier Flash allowlist, server-side) | Google Gemini Free Tier / local Ollama |
| **Hosting** | Vercel (Root Directory: `web`) + external free-tier host for embeddings | Local Python runtime |

---

## Architecture Overview

```text
Browser (Next.js App Router, React, TypeScript, Tailwind CSS)
  ├── Public pages: /, /login, /signup, /forgot-password, /reset-password,
  │                 /about, /help, /faq, /privacy, /terms, /data-deletion, /contact
  ├── Protected pages: /dashboard, /documents, /chat, /knowledge-base, /evaluation, /settings
  │     └── Enforced by src/proxy.ts + server-side requirePageUser() (supabase.auth.getUser())
  └── Direct signed upload URLs for PDF/TXT files (up to 50 MB)
        └── Private Supabase Storage: nexadocs-files/<user_id>/<unique_filename>

Next.js Route Handlers (Node.js runtime — server-only secrets)
  ├── Same-origin CSRF check + per-instance sliding-window rate limiting
  ├── Document extraction, cleaning, chunking -> document_chunks / document_processing_jobs
  ├── HTTP client -> services/embedding_service/ (Bearer auth, 384-dim all-MiniLM-L6-v2)
  ├── Semantic retrieval -> public.match_document_chunks() RPC (user JWT / RLS enforced)
  ├── Google Gemini Free Tier streaming -> chat_messages
  └── Support ticket insert (minimal returning) + nodemailer SMTP (hidden recipient)
```

> **Embedding Compatibility Note:** The live database enforces `extensions.vector(384)` with `all-MiniLM-L6-v2` (`CHECK (embedding_dim = 384)`). PyTorch + `sentence-transformers` exceeds Vercel serverless bundle limits, and Hugging Face's Inference Providers router no longer provides free monthly credits (`$0.00` / HTTP 402). The companion microservice in [`services/embedding_service/`](services/embedding_service/) serves exact L2-normalized 384-dim vectors and must be hosted separately on a compatible host (see [`services/embedding_service/README.md`](services/embedding_service/README.md)).

---

## Repository Structure

```text
document-qa-assistant/
├── web/                           # Next.js 16 (App Router) + TypeScript + Tailwind v4 app
│   ├── .env.example               # Placeholder environment variable names only
│   ├── src/app/                   # 18 pages, 13 API routes, and 2 auth routes
│   ├── src/components/            # Shared UI & workspace components
│   ├── src/lib/                   # Supabase, auth, DB errors, storage, ingestion, embeddings, LLM, eval, email, security
│   └── tests/                     # Node unit tests, mocked integration tests, and Playwright E2E suite
├── services/embedding_service/    # Python FastAPI 384-dim all-MiniLM-L6-v2 microservice + Dockerfile + tests
├── app.py                         # Legacy Streamlit app (preserved intact as fallback)
├── src/                           # Legacy Python RAG, auth, storage, LLM & evaluation modules
├── supabase/migrations/           # Existing 001–004 SQL migrations (do NOT re-run destructively)
├── sample_data/                   # 6 starter AI/ML TXT documents (available locally)
├── docs/                          # Existing technical documentation
├── tests/                         # Existing Python pytest regression suite
├── FINAL_LOCALHOST_VERIFICATION_REPORT.md  # Latest localhost verification results
└── FINAL_PRODUCTION_DEPLOYMENT_REPORT.md   # Latest Vercel deployment checklist & blockers
```

---

## Local Development

### 1. Next.js Application (`web/`)

Requires **Node.js 20+** (tested on Node 24) and **npm**.

```powershell
cd D:\Projects\document-qa-assistant\web
npm install
Copy-Item .env.example .env.local
# Fill in your real values inside .env.local (never commit it!)
npm run dev
```

Open **http://localhost:3000**.

### 2. Optional Companion Embedding Service (`services/embedding_service/`)

```powershell
cd D:\Projects\document-qa-assistant\services\embedding_service
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-onnx.txt
# (Optional local PyTorch fallback: pip install -r requirements-pytorch.txt)
$env:EMBEDDING_SERVICE_SECRET = "replace-with-random-32-byte-secret"
uvicorn main:app --host 127.0.0.1 --port 8000
```

Set matching `EMBEDDING_SERVICE_URL=http://127.0.0.1:8000` and `EMBEDDING_SERVICE_SECRET=...` inside `web/.env.local`.

### 3. Legacy Python / Streamlit Application (Fallback)

```powershell
cd D:\Projects\document-qa-assistant
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py
```

---

## Testing & Verification Commands

Run these repeatable commands from the repository root (PowerShell):

```powershell
# TypeScript strict typecheck
web\node_modules\.bin\tsc.cmd --noEmit -p web\tsconfig.json

# ESLint
npm --prefix web run lint

# Next.js Unit + Mocked Integration Tests (Node 24 native test runner)
npm --prefix web test

# Next.js Production Build
npm --prefix web run build

# FastAPI Embedding Service Unit Tests (offline / mocked model)
py -3.14 -m pytest services/embedding_service/test_service.py -v

# Playwright E2E, Security Headers & Responsive Check (start `next start` on 3125 first)
npm --prefix web run start -- -H 127.0.0.1 -p 3125
# In a second terminal:
$env:NEXADOCS_TEST_URL = "http://127.0.0.1:3125"
py -3.14 web/tests/e2e/verify_app.py

# Full Legacy Python Regression Suite
py -3.14 -m pytest -v

# Hygiene check
git diff --check
```

---

## Environment Variable Names

See [`web/.env.example`](web/.env.example) for the complete placeholder template. **Never commit real values.**

- **Public (`NEXT_PUBLIC_*`, browser-safe):** `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`, `NEXT_PUBLIC_SUPABASE_STORAGE_BUCKET`, `NEXT_PUBLIC_APP_URL`, `NEXT_PUBLIC_PRIVACY_POLICY_VERSION`
- **Server-only LLM:** `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_TIMEOUT_SECONDS`, `GEMINI_MAX_OUTPUT_TOKENS`, `LLM_TEMPERATURE`
- **Server-only Embedding Client & Service:** `EMBEDDING_SERVICE_URL`, `EMBEDDING_SERVICE_SECRET`, `EMBEDDING_MODEL_NAME`, `EMBEDDING_MAX_BATCH_SIZE`, `EMBEDDING_MAX_TEXT_CHARS`, `EMBEDDING_RATE_LIMIT_PER_MINUTE`, `EMBEDDING_BACKEND`
- **Server-only Ingestion & Retrieval Defaults:** `MAX_FILE_SIZE_MB`, `CHUNK_SIZE`, `CHUNK_OVERLAP`, `TOP_K`, `MIN_SIMILARITY_SCORE`
- **Server-only Support Email (hidden from UI):** `SUPPORT_EMAIL`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USERNAME`, `SMTP_PASSWORD`, `SMTP_FROM_EMAIL`, `SMTP_USE_TLS`

---

## Existing Supabase Configuration

This application **reuses your existing Supabase project** without recreating tables or resetting data:
- Tables: `profiles`, `documents`, `document_processing_jobs`, `document_chunks`, `document_embeddings`, `chat_conversations`, `chat_messages`, `evaluation_runs`, `support_tickets`, `policy_acceptances`
- Private Storage bucket: `nexadocs-files`
- RPC: `public.match_document_chunks(...)`
- In Supabase **Authentication → URL Configuration → Redirect URLs**, add `http://localhost:3000/auth/callback` for local development and `https://<your-vercel-domain>/auth/callback` after deploying.

---

## Vercel Deployment Instructions

1. Import this repository in **Vercel → Add New Project**.
2. Set **Root Directory** to `web` and keep Framework Preset as **Next.js**.
3. Configure all required variable **names** from [`web/.env.example`](web/.env.example) in **Vercel → Project Settings → Environment Variables** (never put secrets in `NEXT_PUBLIC_*`).
4. Host `services/embedding_service/` on an approved host that provides sufficient RAM for `sentence-transformers` and set `EMBEDDING_SERVICE_URL` + `EMBEDDING_SERVICE_SECRET` in Vercel.
5. After deploying, add the Vercel `/auth/callback` URL to Supabase Redirect URLs and run live end-to-end verification (two-user RLS isolation, PDF/TXT upload, pgvector indexing, Gemini streaming, and SMTP delivery).

---

## Troubleshooting

- **Protected routes redirect to `/login?error=env_missing`**: Ensure `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` are configured in `web/.env.local` (or Vercel) using the **public/publishable** key, never `service_role` or `sb_secret_`.
- **Embedding service returns 503 or times out**: Confirm `EMBEDDING_SERVICE_URL` and `EMBEDDING_SERVICE_SECRET` match between `web/` and `services/embedding_service/`, and allow cold-start time if hosted on a sleeping free-tier instance.
- **Sample corpus button is hidden on Vercel**: `sample_data/` sits outside the `web/` Root Directory; upload PDF/TXT files directly instead.
- **Gemini errors**: Confirm `GEMINI_API_KEY` is valid and `GEMINI_MODEL` is in the free-tier Flash allowlist (`gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3.6-flash`, `gemini-3.8-flash`).

---

## Security & Privacy Considerations

- **No frontend secret exposure**: `GEMINI_API_KEY`, SMTP credentials, `EMBEDDING_SERVICE_SECRET`, and privileged keys remain strictly server-only.
- **Strict key guard**: `getPublicSupabaseConfig()` refuses to initialize if a `service_role` JWT or `sb_secret_` key is mistakenly passed.
- **CSRF & rate limiting**: State-changing routes verify same-origin (`verifySameOrigin`) and apply per-instance sliding-window rate limits (note: on multi-instance serverless deployments, pair with Redis/Upstash for global distributed limits).
- **RLS enforced everywhere**: Every database query, vector RPC, and Storage operation uses the authenticated user's JWT session cookies.
- **Safe RAG prompts**: Retrieved passages are enclosed inside `<untrusted_document_context>` delimiters.
- **Redacted logs**: PostgreSQL error helpers redact JWTs, Bearer tokens, API keys, passwords, and emails.

---

## License

This project is licensed under the **MIT License** — see [LICENSE](LICENSE) for details.
