# NexaDocs

> **Your documents. Your knowledge. Intelligently connected.**

A multi-user **Document Question Answering (RAG) Workspace** deployed on **Vercel** using **Next.js (App Router)** for the frontend and a **Vercel Python FastAPI + ONNX Runtime FP32** microservice for 384-dimensional `all-MiniLM-L6-v2` embeddings — backed by **Supabase (Auth, PostgreSQL, `pgvector`, private Storage)** and **Google Gemini API (Free Tier)**.

- **Production Frontend:** [https://rag-nexadocs.vercel.app/](https://rag-nexadocs.vercel.app/)
- **Embedding API Service:** `https://nexa-docs-seven.vercel.app/` *(server-to-server Bearer-authenticated endpoint; public `GET /health` only)*
- **GitHub Repository:** [https://github.com/prathyushcm/NexaDocs](https://github.com/prathyushcm/NexaDocs)
- **License:** [MIT](LICENSE)

> **Verification Transparency:** Local build, unit/mocked integration tests, ONNX parity benchmarks, and public live health/auth checks (`GET /health` `200`, unauthenticated `POST /embed` `401`) have been directly verified. Authenticated live ONNX inference on Vercel was reported passing by the deployment owner. Full end-to-end live production smoke tests on `https://rag-nexadocs.vercel.app/` (multi-account RLS, live Gemini chat, citations, and evaluation against production Supabase) remain recommended post-release checks. See [docs/TESTING.md](docs/TESTING.md).

---

## Documentation Index

| Guide | Purpose |
| --- | --- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Two-project Vercel architecture, RAG workflow, and legacy fallback |
| [docs/FEATURES.md](docs/FEATURES.md) | Implemented features and honest current limitations |
| [docs/PROJECT_STRUCTURE.md](docs/PROJECT_STRUCTURE.md) | Repository directory layout and key entrypoints |
| [docs/LOCAL_SETUP.md](docs/LOCAL_SETUP.md) | Windows PowerShell setup for frontend, embedding API, and Streamlit fallback |
| [docs/ENVIRONMENT_VARIABLES.md](docs/ENVIRONMENT_VARIABLES.md) | Every env var name across `web/`, `services/embedding_service/`, and root fallback |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Two-project Vercel-only deployment guide and Supabase Redirect URLs |
| [docs/EMBEDDING_SERVICE.md](docs/EMBEDDING_SERVICE.md) | FastAPI `/health` & `/embed` contract, ONNX FP32 vs PyTorch, SHA-256 cache |
| [docs/DATABASE_AND_SUPABASE.md](docs/DATABASE_AND_SUPABASE.md) | Tables, `001`–`004` migrations, `pgvector`, RPC, RLS, and Storage bucket |
| [docs/SECURITY.md](docs/SECURITY.md) | Auth, CSRF, RLS, upload validation, prompt framing, and privacy notes |
| [docs/TESTING.md](docs/TESTING.md) | Commands and verified local vs live test status |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Known issues and exact verified fixes |
| [docs/CHANGELOG.md](docs/CHANGELOG.md) | Release and migration history |
| [docs/FINAL_GITHUB_RELEASE_REPORT.md](docs/FINAL_GITHUB_RELEASE_REPORT.md) | Final release audit, cleanup, checks, and limitations |

Historical snapshots are archived in `docs/reports/` (`LOCALHOST_VERIFICATION_REPORT.md`, `ONNX_BENCHMARK_REPORT.md`, `VERCEL_DEPLOYMENT_REPORT.md`). Legacy Streamlit reference docs remain preserved in `docs/` (`SETUP.md`, `installation.md`, `PRODUCTION_SETUP.md`, `SECURITY_AND_ARCHITECTURE.md`, `LEGACY_STREAMLIT_ARCHITECTURE.md`, `workflow.md`, `evaluation_report.md`, `project_report.md`).

---

## Architecture Overview

NexaDocs runs as **two independently deployed Vercel projects** built from the same `main` branch, sharing an existing Supabase project and Google Gemini Free Tier API:

```mermaid
flowchart TB
    Browser["Browser / User\n(https://rag-nexadocs.vercel.app)"]
    Web["Project A: Next.js 16 (web/)\nApp Router + API Route Handlers"]
    Emb["Project B: FastAPI + ONNX FP32\n(services/embedding_service/)"]
    SBAuth["Supabase Auth\n(HTTP-only SSR Cookies)"]
    SBStorage[("Supabase Private Storage\nnexadocs-files")]
    SBDB[("Supabase PostgreSQL + pgvector\nvector(384) + FORCE RLS")]
    Gemini["Google Gemini API\n(Free Tier Flash Allowlist)"]
    SMTP["Optional SMTP Server\n(Hidden Support Recipient)"]

    Browser -->|"HTTPS"| Web
    Browser -->|"Signed Upload URL\n(PDF/TXT <= 50 MB)"| SBStorage
    Web -->|"Session / JWT"| SBAuth
    Web -->|"Bearer Token HTTPS\n/embed (384-dim L2)"| Emb
    Web -->|"User JWT + RLS\nmatch_document_chunks()"| SBDB
    Web -->|"Signed Download"| SBStorage
    Web -->|"Server-only NDJSON Stream"| Gemini
    Web -->|"Server-only Support Mail"| SMTP
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the complete indexing and query sequence diagrams.

---

## Main Features

- **Authentication & Sessions** — Sign up, email confirmation, sign in, password recovery (`/auth/callback` supporting PKCE and `token_hash`), CSRF-safe sign out (`/auth/signout`), and protected workspace routes via `@supabase/ssr`.
- **Private Document Vault** — Drag-and-drop PDF/TXT upload (up to `50 MB` via direct signed URLs), extension + magic-byte checks, SHA-256 deduplication, processing job tracking, safe re-indexing, downloads, and deletion.
- **Grounded RAG Chat & Citations** — Multi-turn workspace (`chat_conversations`, `chat_messages`), document filtering, `<untrusted_document_context>` prompt framing, bounded conversation history (last 6 messages), NDJSON Gemini streaming with Stop/Abort support, and expandable source citations with page numbers and similarity scores.
- **Knowledge Base & Evaluation** — Document/chunk inspection plus an evaluation dashboard (12-question benchmark, custom Q&A mode, `Precision` / `Recall` / `F1-Score` / `Accuracy` / 2×2 Confusion Matrix where ground truth applies, JSON export, and `evaluation_runs` history).
- **Settings, Help & Legal** — 5-tab Settings (`Profile`, `Preferences`, `Security`, `Legal and Policies`, non-executing `Account Deletion` notice), Help Center, FAQ, Privacy Policy, Terms of Service, Data Deletion info, and Contact & Support (`support_tickets` + optional server-side SMTP with recipient hidden from UI).
- **Legacy Streamlit Fallback** — Original root Python/Streamlit workspace (`app.py`, `src/`) preserved intact for local/offline fallback (SQLite, FAISS, Ollama).

See [docs/FEATURES.md](docs/FEATURES.md) for details and current limitations (including that self-service full Supabase Auth account deletion is intentionally not executed from client/frontend code).

---

## Technology Stack

| Layer | Production (`web/` & `services/embedding_service/`) | Legacy Fallback (Root) |
| --- | --- | --- |
| **Frontend** | Next.js `16.5.3` (App Router), React `19.3.1`, TypeScript `5`, Tailwind CSS `4.3.3` | Python + Streamlit (`app.py`) |
| **Backend / API** | Next.js Route Handlers (`14` API + `2` auth routes, `zod ^4.6.7`) | Python (`src/`) |
| **Embeddings** | FastAPI + ONNX Runtime FP32 (`all-MiniLM-L6-v2`, `384`-dim, L2-normalized) | `sentence-transformers` (PyTorch CPU) |
| **Vector Store** | Supabase PostgreSQL + `pgvector` (`extensions.vector(384)`, HNSW cosine) | Supabase `pgvector` / local `faiss-cpu` |
| **Auth & Storage** | Supabase Auth (`@supabase/ssr ^0.12.7`) + private bucket `nexadocs-files` | Supabase Auth / SQLite `scrypt` |
| **LLM** | Google Gemini API (`@google/genai ^3.12.0`, Free Tier Flash allowlist) | Gemini Free Tier / local Ollama |
| **Email** | `nodemailer ^11.1.0` (optional SMTP) | Python `smtplib` |
| **Hosting** | Two Vercel projects (`web` + `services/embedding_service`, Hobby Fluid Compute) | Local Python |

---

## RAG Workflow Summary

1. **Ingestion:** PDF (`unpdf`) or TXT (UTF-8 / Latin-1) → NFKC text cleaning → overlapping chunking (`650` chars, `120` overlap default) → `document_chunks`.
2. **Embedding:** Next.js server calls Project B (`POST /embed`, batches up to `32` chunks) → ONNX Runtime FP32 micro-batches of `8` → L2-normalized `384`-dim vectors → `document_embeddings`.
3. **Retrieval:** User question is embedded with the same `all-MiniLM-L6-v2` model → `public.match_document_chunks()` RPC executes cosine search strictly scoped to `auth.uid()` under `FORCE ROW LEVEL SECURITY`.
4. **Generation:** Top-K chunks are wrapped in `<untrusted_document_context>` with up to `6` prior owned messages → Google Gemini streams a grounded, cited response over NDJSON → saved to `chat_messages`.

---

## Embedding Service Overview

Project B (`services/embedding_service/`) serves `sentence-transformers/all-MiniLM-L6-v2` using **official ONNX FP32 weights** on Vercel Python `3.12`:

- Exact `1.000000` cosine parity (`max_abs_diff = 0.000000`) against PyTorch reference vectors in local Windows benchmarks — zero database migration or re-indexing required.
- No PyTorch / `sentence-transformers` / CUDA installed on Vercel (`pyproject.toml` isolates PyTorch in `[project.optional-dependencies].pytorch`).
- Weights (`onnx/model.onnx` `90,405,214` B + `tokenizer.json` `466,247` B) are never committed to Git; downloaded once per cold container into writable `/tmp/nexadocs_onnx` with SHA-256 verification and reused from memory across warm requests.
- Every `POST /embed` request requires `Authorization: Bearer <EMBEDDING_SERVICE_SECRET>`.

Full contract and benchmarks: [docs/EMBEDDING_SERVICE.md](docs/EMBEDDING_SERVICE.md).

---

## Project Directory Structure

```text
document-qa-assistant/
├── web/                           # Vercel Project A — Next.js 16 App Router frontend & API routes
├── services/embedding_service/    # Vercel Project B — FastAPI + ONNX FP32 embedding API
├── app.py                         # Legacy Streamlit fallback UI
├── src/                           # Legacy Python RAG, auth, storage, LLM & evaluation modules
├── supabase/migrations/           # SQL migrations 001–004 (do NOT re-run destructively)
├── sample_data/                   # 6 starter AI/ML TXT documents
├── docs/                          # Current documentation + reports/ archive + legacy guides
├── tests/                         # Python pytest regression suite
├── .env.example                   # Root legacy Streamlit env template (placeholders only)
├── requirements.txt               # Root legacy Streamlit dependencies
└── LICENSE                        # MIT License
```

Full tree: [docs/PROJECT_STRUCTURE.md](docs/PROJECT_STRUCTURE.md).

---

## Quick Start (Local Development)

Requires **Node.js `20+`**, **npm**, and **Python `3.12`–`3.14`**. Full walkthrough: [docs/LOCAL_SETUP.md](docs/LOCAL_SETUP.md).

```powershell
# 1. Start the Next.js frontend (Project A)
cd D:\Projects\document-qa-assistant\web
npm ci
Copy-Item .env.example .env.local
# Edit .env.local with your Supabase, Gemini, and embedding values (never commit it)
npm run dev

# 2. Optional: start the local embedding API (Project B) in another terminal
cd D:\Projects\document-qa-assistant\services\embedding_service
py -3.14 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-onnx.txt
$env:EMBEDDING_BACKEND = "onnxruntime"
$env:EMBEDDING_SERVICE_SECRET = "replace-with-random-32-byte-secret"
uvicorn main:app --host 127.0.0.1 --port 8001
```

For full variable descriptions (placeholders only), see [docs/ENVIRONMENT_VARIABLES.md](docs/ENVIRONMENT_VARIABLES.md).

---

## Deployment (Vercel Only)

1. **Project B (`services/embedding_service`):** Root Directory `services/embedding_service`, native Vercel Python `3.12` (`pyproject.toml` + `vercel.json`), set `EMBEDDING_BACKEND=onnxruntime` and `EMBEDDING_SERVICE_SECRET`.
2. **Project A (`web`):** Root Directory `web`, Next.js preset (`web/vercel.json`), set `NEXT_PUBLIC_APP_URL`, Supabase public vars, `EMBEDDING_SERVICE_URL=https://<project-b-domain>`, matching `EMBEDDING_SERVICE_SECRET`, and free-tier `GEMINI_API_KEY`.
3. **Supabase Auth:** Add `https://rag-nexadocs.vercel.app/auth/callback` to **Authentication → URL Configuration → Redirect URLs** (keep `http://localhost:3000/auth/callback` for local development).

Full guide: [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

---

## Testing

```powershell
# Frontend typecheck, lint, unit/mocked integration tests, and build
web\node_modules\.bin\tsc.cmd --noEmit -p web\tsconfig.json
npm --prefix web run lint
npm --prefix web test
npm --prefix web run build

# Embedding service tests (10 tests incl. ONNX/PyTorch parity if local weights exist)
py -3.14 -m pytest services/embedding_service/test_service.py -v

# Full Python fallback regression suite
py -3.14 -m pytest -v
```

Latest recorded outcomes and known Windows FAISS collection note: [docs/TESTING.md](docs/TESTING.md).

---

## Security & Privacy Highlights

- **Per-user isolation:** User JWTs + `FORCE ROW LEVEL SECURITY` on all user-owned Supabase tables and `match_document_chunks()`; private Storage bucket `nexadocs-files`.
- **No service-role key in frontend:** `getPublicSupabaseConfig()` actively refuses `service_role` / `sb_secret_` keys.
- **CSRF & security headers:** `verifySameOrigin()` on mutation routes plus `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, and `Permissions-Policy`.
- **LLM & upload hygiene:** `<untrusted_document_context>` prompt framing, PDF magic-byte checks, SHA-256 deduplication, and hidden support email recipient.
- **No secrets in Git:** `.env`, `.env.local`, `.streamlit/secrets.toml`, `*.onnx`, `model_cache/`, `data/`, and private backups are ignored.

Details: [docs/SECURITY.md](docs/SECURITY.md).

---

## Limitations & Known Constraints

- **Self-service Auth account deletion** is intentionally unimplemented in frontend/user-JWT routes (requires an approved privileged server endpoint holding `service_role`).
- **Gemini Free Tier** applies provider rate/quota limits and Google's free-tier data policy — do not upload confidential/regulated data when using a free-tier key.
- **Ephemeral `/tmp` cache** on Vercel Python (`500 MB`) resets on cold containers; first cold `/embed` downloads and SHA-256-verifies `86.7 MB` of weights once per instance.
- **In-memory rate limiting** in both Next.js and FastAPI is per serverless instance (not globally distributed across regions/instances).
- **Localhost Streamlit fallback** (`app.py`, `src/`) uses local FAISS/Ollama/SQLite only when Supabase/Gemini are disabled or forced offline.

---

## Troubleshooting

See [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) for verified fixes covering Vercel Python installs, `GEMINI_MODEL` allowlist errors, port conflicts, Supabase callback URLs, and Windows `faiss/swigfaiss.py` collection collisions.

---

## Contributing

1. Fork the repository and create a feature branch from `main`.
2. Never commit `.env*` (except `.env.example`), API keys, model weights (`*.onnx`), databases, or personal documents.
3. Run the relevant checks from [docs/TESTING.md](docs/TESTING.md) before opening a pull request.
4. Keep changes minimal, preserve multi-user RLS isolation, and avoid altering `vector(384)` dimensionality without a coordinated migration plan.

---

## License

This project is licensed under the **MIT License** — see [LICENSE](LICENSE) for details.
Copyright (c) 2026 NexaDocs Contributors.
