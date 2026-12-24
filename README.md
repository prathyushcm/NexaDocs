# NexaDocs

> **Your documents. Your knowledge. Intelligently connected.**

**[Live Demo](https://rag-nexadocs.streamlit.app/)** · **[GitHub Source Code](https://github.com/prathyushcm/NexaDocs)**

A multi-user **Document Question Answering (RAG) Workspace** built with **Python**, **Streamlit**, **Supabase (Auth, private Storage & PostgreSQL `pgvector`)**, **sentence-transformers (`all-MiniLM-L6-v2`)**, **Google Gemini API (Free Tier)**, and full local fallback (**SQLite**, **FAISS**, **Ollama**).

---

## Problem Statement

People working with long PDFs, technical manuals, research papers, and notes struggle to find exact answers quickly using basic keyword search. General-purpose AI chatbots often guess or hallucinate without grounding answers in your actual files.

**NexaDocs** solves this by indexing your private PDF and TXT documents as semantic vectors, retrieving only the most relevant excerpts for your account, and generating **source-cited answers** with document names, page numbers, chunk IDs, similarity scores, and expandable context.

---

## Main Features

- **Multi-User Authentication & Isolation** — Supabase Auth (sign up, email verification, sign in, token refresh, sign out, password recovery via PKCE / `token_hash`) with strict Row Level Security (`auth.uid() = user_id`), plus an offline SQLite `scrypt` fallback with brute-force lockout.
- **Persistent Cloud Document Storage** — Private Supabase Storage bucket (`nexadocs-files`) scoped under `<user_id>/<unique_filename>` with upload, list, download, safe replace, and rollback-protected delete.
- **Hybrid Vector Storage (`pgvector` + FAISS Fallback)** — Persistent 384-dimensional embeddings stored in Supabase PostgreSQL `pgvector` (HNSW cosine index, composite tenant-safe foreign keys, `SECURITY INVOKER` RPC) with automatic local FAISS fallback for offline development.
- **Dual LLM Support (Gemini Free Tier + Ollama Fallback)** — Uses Google's official `google-genai` SDK strictly restricted to free-tier-eligible Flash models (`vertexai=False`; never silently switches to paid models), with local Ollama (`llama3.2:3b`) as an offline fallback.
- **Document Processing Pipeline** — Drag-and-drop multi-file upload, PDF magic-byte & TXT binary validation, SHA-256 duplicate detection, page-preserving extraction, configurable chunking, processing job stage tracking (`document_processing_jobs`), and duplicate-free re-indexing.
- **Source-Cited Chat Workspace** — Streaming answers, optional document filtering, persistent chat history, expandable retrieved chunks, similarity scores, and prompt-injection framing (`<untrusted_document_context>`).
- **Evaluation Dashboard** — Built-in 12-question benchmark suite computing Retrieval Hit Rate, Keyword Coverage, Token F1, and Grounding Score with Altair charts and saved evaluation history.
- **Guided Experience & Legal Pages** — Separate Landing / Sign In / Sign Up / Reset Password pages, interactive 7-step cross-page Product Tour, searchable Help Center & FAQ, versioned Privacy Policy acceptance, Terms of Service, Data Deletion page, and Contact & Support tickets (`NX-`).
- **Dark / Light Theme** — Luxury minimalist gold, white, light-grey, and charcoal theme toggled via an interactive pull-cord lamp control.

---

## Technology Stack

| Layer | Cloud Mode (Default when configured) | Local Fallback Mode |
| --- | --- | --- |
| **Frontend** | Python + Streamlit | Python + Streamlit |
| **Authentication** | Supabase Auth (JWT + RLS) | SQLite (`hashlib.scrypt` + sessions) |
| **File Storage** | Supabase Storage (`nexadocs-files`, private) | `data/users/<user_id>/documents/` |
| **Vector Database** | Supabase PostgreSQL + `pgvector` (384-dim HNSW) | `faiss-cpu` (`IndexFlatIP`) |
| **Embeddings** | `sentence-transformers/all-MiniLM-L6-v2` (384-dim) | `sentence-transformers/all-MiniLM-L6-v2` |
| **LLM Inference** | Google Gemini API Free Tier (`google-genai`) | Ollama (`llama3.2:3b`) |
| **Document Parsing** | `pypdf` + `langchain-text-splitters` | `pypdf` + `langchain-text-splitters` |
| **Charts & Data** | Altair, Pandas, NumPy | Altair, Pandas, NumPy |
| **Testing** | `pytest` (offline mocked tests) | `pytest` |

---

## Architecture & How the RAG Pipeline Works

```text
PDF / TXT Upload
  → Validation (extension, size, signature, SHA-256)
  → Upload to private Storage (`nexadocs-files/<user_id>/<file>`)
  → In-memory extraction (`document_loader.py`) & cleaning (`text_cleaner.py`)
  → Overlapping chunking (`text_splitter.py`: default 650 chars, 120 overlap)
  → L2-normalized 384-dim embeddings (`all-MiniLM-L6-v2`)
  → Batch persistence in `document_chunks` + `document_embeddings` (job stages in `document_processing_jobs`)

User Question
  → Embed question with `all-MiniLM-L6-v2` (384-dim)
  → Call `public.match_document_chunks()` RPC (cosine similarity, RLS-enforced, optional doc filters)
  → Wrap retrieved excerpts in `<untrusted_document_context>` tags (`prompt_templates.py`)
  → Stream answer from Gemini Free Tier (or local Ollama fallback)
  → Display answer + source filenames, page numbers, similarity scores & chunk context
```

See [docs/architecture.md](docs/architecture.md) for the full Mermaid diagram, data flow, and security boundaries.

---

## Supabase Integration Overview

When `SUPABASE_URL` and `SUPABASE_KEY` (publishable/anon key) are configured:
- **Authentication**: Each user gets an isolated JWT session; requests create a fresh uncached Supabase client scoped with `Authorization: Bearer <access_token>` so PostgreSQL **Row Level Security (`FORCE ROW LEVEL SECURITY`)** is enforced everywhere.
- **Storage**: Uploaded PDF/TXT files live in the private `nexadocs-files` bucket under `<user_id>/<unique_filename>`.
- **Database Tables**:
  - Core: `profiles`, `documents` (`status`: `uploaded`, `processing`, `ready`, `failed`), `policy_acceptances`, `support_tickets`, `chat_conversations`, `chat_messages`, `evaluation_runs`
  - Cloud RAG (`pgvector` in `extensions` schema): `document_processing_jobs`, `document_chunks`, `document_embeddings` (composite tenant-safe FKs, `ON DELETE CASCADE`)
  - Retrieval RPC: `public.match_document_chunks(query_embedding, match_count, min_similarity, expected_model, filter_document_ids)` (`SECURITY INVOKER`, `PUBLIC`/`anon` revoked, `authenticated` granted)

SQL migrations are located in `supabase/migrations/` (`001`–`004`). See [docs/SETUP.md](docs/SETUP.md) for exact migration order for fresh vs. existing projects.

---

## Gemini API Integration & Ollama Fallback

`LLM_BACKEND` controls answer generation without changing any code:
- `auto` *(default)* — Uses **Google Gemini Free Tier** when `GEMINI_API_KEY` is configured; otherwise falls back to local **Ollama**.
- `gemini` — Requires `GEMINI_API_KEY` and enforces a strict free-tier Flash allowlist (`gemini-3.5-flash-lite` default, `gemini-3.1-flash-lite`, `gemini-3.6-flash`, `gemini-3.8-flash`). Retired models (`gemini-2.0-flash`, `gemini-2.5-flash`) and paid flagship models are rejected explicitly.
- `ollama` — Uses a local Ollama server (`http://localhost:11434`, default `llama3.2:3b`).

Rate limits (`429` / `RESOURCE_EXHAUSTED`), invalid keys, retired models, timeouts, and network errors degrade gracefully while still showing retrieved document excerpts.

> **Privacy note on Gemini Free Tier:** Prompts and retrieved document chunks sent via the Google AI Studio Free Tier may be used by Google to improve its models. Use `LLM_BACKEND=ollama` for confidential or sensitive documents.

---

## Project Folder Structure

```text
document-qa-assistant/
├── app.py                              # Main Streamlit entry point & UI
├── supabase_client.py                  # Uncached per-user-JWT Supabase client factory
├── requirements.txt                    # Python dependencies
├── Dockerfile                          # Container definition (PORT-aware + healthcheck)
├── .env.example                        # Environment variable template (placeholders only)
├── .gitignore                          # Excludes secrets, DBs, uploads, indexes, caches
├── .streamlit/config.toml              # Safe Streamlit theme/server config (no secrets)
├── config/settings.py                  # Centralized environment-backed configuration
├── components/pull_lamp/index.html     # Interactive hanging lamp theme toggle
├── src/
│   ├── auth/                           # Auth adapters (Supabase & SQLite) + workspaces
│   ├── embeddings/embedding_model.py   # Shared all-MiniLM-L6-v2 wrapper (384-dim)
│   ├── evaluation/                     # 12-question RAG benchmark & metrics
│   ├── ingestion/                      # PDF/TXT loader (path + bytes), cleaner, splitter
│   ├── llm/                            # Gemini Free Tier client, Ollama client, prompts
│   ├── rag/rag_pipeline.py             # End-to-end RAG orchestrator
│   ├── retrieval/retriever.py          # Semantic retriever (pgvector & FAISS)
│   ├── storage/supabase_document_store.py # Private Storage + documents table adapter
│   ├── ui/pages_info.py                # Help Center, FAQ, Legal & Support pages
│   ├── utils/                          # File validation, SHA-256, logging
│   └── vectorstore/                    # Supabase PgVectorStore & local FAISSVectorStore
├── supabase/migrations/                # 001–004 incremental SQL migrations
├── sample_data/                        # 6 starter AI/ML TXT documents
├── tests/                              # Automated pytest suite (mocked offline tests)
└── docs/                               # Setup, architecture, workflow & production docs
```

---

## Quick Start (Windows PowerShell)

For detailed Supabase, Gemini, and Ollama configuration steps, see **[docs/SETUP.md](docs/SETUP.md)**.

### 1. Prerequisites
- **Python 3.11–3.14** (`py --version`)
- **Git** (optional for cloning)
- Optional: Free **Supabase** project + free **Google AI Studio** API key, *or* **Ollama** for 100% offline local mode.

### 2. Create & Activate a Virtual Environment
```powershell
cd D:\Projects\document-qa-assistant
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```
*(If PowerShell blocks activation, run `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser` once.)*

### 3. Install Dependencies
```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure Environment Variables
Copy `.env.example` to `.env` and fill in placeholders (or use `.streamlit/secrets.toml`):
```powershell
Copy-Item .env.example .env
```
Minimum values:
- **Cloud mode**: `SUPABASE_URL`, `SUPABASE_KEY` (publishable/anon key only), `GEMINI_API_KEY`
- **Offline local mode**: leave Supabase & Gemini blank, or set `AUTH_BACKEND=sqlite`, `VECTOR_BACKEND=faiss`, `LLM_BACKEND=ollama`

### 5. Run NexaDocs
```powershell
streamlit run app.py
```
*(Or without activating a venv: `py -3.14 -m streamlit run app.py`)*

Open **http://localhost:8501** in your browser.

---

## Supported Formats & How to Use

- **Supported Formats**: Text-based **`.pdf`** and **`.txt`** (up to `MAX_FILE_SIZE_MB`, default `50 MB`). Scanned/image-only PDFs require OCR before upload. Binary/executable payloads and spoofed extensions are rejected automatically.
- **Upload Documents**: Go to **Documents**, drag and drop PDF/TXT files (or click to browse), and click **Process & Index Documents**. You can also load the 6 starter AI/ML files in one click.
- **Ask Questions**: Go to **Chat Workspace**, optionally restrict retrieval with **Filter documents**, type a question, and inspect cited sources, page numbers, similarity scores, and retrieved excerpts.
- **Manage Knowledge Base**: Search, filter, inspect chunks, re-index without duplicates, replace files safely, or delete documents (cascading cleanly through Storage, chunks, and embeddings).
- **Evaluate Quality**: Open **Evaluation**, adjust Top-K, and run the benchmark suite to measure Hit Rate, Keyword Coverage, Token F1, and Grounding Score.

---

## Security & Privacy

- **Zero frontend service-role keys**: `supabase_client.py` explicitly rejects `sb_secret_` and `service_role` JWTs.
- **Strict tenant isolation**: Every Supabase query and Storage call uses the authenticated user's own JWT with `FORCE ROW LEVEL SECURITY`.
- **Safe password recovery**: Uses PKCE (`?code=`) or `?token_hash=...&type=recovery`, strips query params immediately, and never puts access/refresh tokens in URLs or logs.
- **Upload & prompt hardening**: Magic-byte PDF checks, binary TXT rejection, path-traversal guards, SHA-256 deduplication, and `<untrusted_document_context>` prompt boundaries.
- **Local secrets stay untracked**: `.env`, `.env.*` (except `.env.example`), `.streamlit/secrets.toml`, `*.db`, `*.faiss`, `data/users/`, and `*.log` are excluded in `.gitignore`.
- **Account deletion note**: Full deletion of a Supabase Auth account requires a server-side Edge Function holding the `service_role` key; NexaDocs intentionally refuses to fake Auth deletion from the frontend.

---

## Troubleshooting

| Issue | Solution |
| --- | --- |
| `GEMINI_API_KEY is not configured` | Add `GEMINI_API_KEY` to `.env` or `.streamlit/secrets.toml`, or set `LLM_BACKEND=ollama`. |
| Gemini `429` / quota exceeded | Wait briefly and retry, or switch temporarily to `LLM_BACKEND=ollama`. |
| `Model ... not allowed in free-tier-only mode` | Set `GEMINI_MODEL=gemini-3.5-flash-lite` (or another approved free-tier Flash model). |
| `Cannot connect to Ollama at http://localhost:11434` | Install Ollama, start `ollama serve`, and run `ollama pull llama3.2:3b`. |
| Supabase table/RPC missing error | Review and apply the migrations in `supabase/migrations/` (see [docs/SETUP.md](docs/SETUP.md)). |
| `ModuleNotFoundError: No module named 'streamlit'` | Activate your `.venv` first or run via the Python interpreter where packages are installed (e.g., `py -3.14 -m streamlit run app.py`). |
| Scanned PDF says no extractable text | Use a text-based PDF or run OCR before uploading. |

---

## Running Tests

All automated unit tests run offline using mocked Supabase/Gemini clients (zero paid API calls):

```powershell
pytest -v
```

---

## Deployment Preparation

- The repository includes a `PORT`-aware [Dockerfile](Dockerfile) with a `/_stcore/health` check and safe [.streamlit/config.toml](.streamlit/config.toml).
- For **free cloud deployment** (e.g., Streamlit Community Cloud):
  - Set `SUPABASE_URL`, `SUPABASE_KEY`, `SUPABASE_STORAGE_BUCKET=nexadocs-files`, `GEMINI_API_KEY`, `LLM_BACKEND=gemini`, `VECTOR_BACKEND=pgvector`, `APP_BASE_URL=<your-deployed-url>` in platform secrets.
  - Note: `sentence-transformers` + PyTorch can exceed free 1 GB RAM limits on some hosts; offloading embeddings to a remote TEI/API endpoint is recommended before scaling publicly.
  - Add your deployed URL to Supabase **Authentication → URL Configuration → Redirect URLs**.
- See [docs/PRODUCTION_SETUP.md](docs/PRODUCTION_SETUP.md) and [docs/SECURITY_AND_ARCHITECTURE.md](docs/SECURITY_AND_ARCHITECTURE.md) for production checklists.

---

## Future Improvements

- Remote/serverless embedding generation endpoint (remove PyTorch memory footprint from Streamlit host).
- Server-side Supabase Edge Function for one-click permanent Auth account deletion.
- Background ingestion worker / queue for very large multi-hundred-page PDFs.
- OCR support for scanned/image-only PDFs and DOCX/Markdown formats.
- Hybrid lexical + semantic search (BM25 / Postgres `tsvector` + `pgvector` RRF).
- Per-user rate limiting and usage quotas for multi-tenant public deployments.

---

## Contributing

1. Fork the repository and create a feature branch (`git checkout -b feat/your-feature`).
2. Never commit `.env`, `.streamlit/secrets.toml`, uploaded documents, or local database files.
3. Keep tests offline-safe (mock external APIs; no paid calls in CI) and run `pytest -v`.
4. Open a clear pull request describing what changed and how it was tested.

---

## License

This project is licensed under the **MIT License** — see [LICENSE](LICENSE) for details.
