# System Architecture — NexaDocs

This document describes the modular hybrid architecture of **NexaDocs**, supporting both hosted **Supabase (`Auth`, `Storage`, `pgvector`) + Google Gemini Free Tier** and full offline local fallback (**SQLite**, **FAISS**, **Ollama**).

## High-Level Architecture Diagram

```mermaid
flowchart TB
    subgraph UI["Frontend Layer (Streamlit — app.py)"]
        U1["Landing / Auth / Reset Password"]
        U2["Dashboard & Chat Workspace"]
        U3["Documents Upload & Vault"]
        U4["Knowledge Base Explorer"]
        U5["Evaluation & Settings"]
        U6["Help, FAQ, Legal & Support"]
    end

    subgraph AUTH["Auth & Session Layer"]
        SB_AUTH["SupabaseAuthService\n(User JWT per request)"]
        SQ_AUTH["AuthService\n(SQLite scrypt fallback)"]
        SB_CLI["supabase_client.py\n(Uncached publishable-key factory)"]
    end

    subgraph ORCH["RAG Orchestration"]
        P["RAGPipeline\n(src/rag/rag_pipeline.py)"]
        E["RAGEvaluator\n(src/evaluation/evaluator.py)"]
        C["AppConfig\n(config/settings.py)"]
    end

    subgraph ING["Ingestion Pipeline"]
        L["document_loader.py\n(Path & BytesIO PDF/TXT)"]
        CL["text_cleaner.py\n(NFKC & regex)"]
        SP["text_splitter.py\n(RecursiveCharacterTextSplitter)"]
    end

    subgraph VEC["Embedding & Retrieval"]
        EM["EmbeddingModel\n(all-MiniLM-L6-v2, 384-dim)"]
        PG["PgVectorStore\n(Supabase pgvector HNSW)"]
        FS["FAISSVectorStore\n(Local IndexFlatIP fallback)"]
        RT["SemanticRetriever\n(Top-K cosine + doc filters)"]
    end

    subgraph LLM["Generation Layer"]
        PT["prompt_templates.py\n(<untrusted_document_context>)"]
        GM["GeminiClient\n(google-genai, Free Tier only)"]
        OL["OllamaClient\n(Local REST fallback)"]
    end

    subgraph DATA["Storage Backends"]
        SB_ST["Supabase Storage\n(nexadocs-files, private)"]
        SB_DB["Supabase PostgreSQL\n(RLS + FORCE RLS + pgvector)"]
        LOC["Local Disk Fallback\n(data/users/<user_id>/)"]
    end

    UI --> SB_AUTH & SQ_AUTH
    SB_AUTH --> SB_CLI
    UI --> P
    U5 --> E --> P
    C --> P
    P --> L --> CL --> SP --> EM
    EM --> PG & FS
    P --> RT --> EM
    RT --> PG & FS
    P --> PT --> GM & OL
    PG --> SB_DB
    UI --> SB_ST
    FS & SQ_AUTH --> LOC
```

## Layer Responsibilities

### 1. Frontend & Navigation (`app.py`, `src/ui/pages_info.py`)
- Separate public landing page, Sign In, Registration (with versioned Privacy Policy & Terms acknowledgment), and Set New Password recovery view.
- Authenticated workspace with fixed left sidebar, interactive pull-cord lamp theme toggle (`components/pull_lamp/index.html`), circular initials profile menu, and 7-step cross-page Product Tour.
- `PgVectorStore` instances are created per request using the current user's session JWT—never cached globally across users in `@st.cache_resource`. Only the read-only `EmbeddingModel` is shared across users in RAM.

### 2. Authentication & Security Boundaries (`src/auth/`, `supabase_client.py`)
- `supabase_client.py` creates a fresh, uncached client per call attaching `Authorization: Bearer <access_token>` to **both** PostgREST and Storage headers. It explicitly rejects `sb_secret_` and `service_role` keys.
- Password recovery supports PKCE (`?code=`) and email template links (`?token_hash=...&type=recovery`), immediately strips query params from the URL, and stores the short-lived recovery session only in `st.session_state`.
- Local fallback `src/auth/auth_service.py` uses `hashlib.scrypt`, brute-force lockout, and hashed session tokens in SQLite.

### 3. Document Storage (`src/storage/supabase_document_store.py`)
- Validates extensions (`.pdf`, `.txt`), max size, PDF `%PDF-` signature, and non-binary TXT content.
- Stores objects under `<user_id>/<unique_filename>` in private bucket `nexadocs-files`.
- Prevents orphaned objects via rollback on metadata failure, Storage-first deletion, and safe replace (upload new → update DB → delete old).
- Uses SHA-256 hash + `(file_name, file_size_bytes)` deduplication (ignoring `failed` rows).

### 4. Ingestion & Chunking (`src/ingestion/`)
- `document_loader.py` supports both disk paths (`load_document`) and zero-disk-IO byte streams (`load_document_bytes`) for cloud ingestion.
- `text_cleaner.py` performs Unicode NFKC normalization, strips zero-width chars, and rejoins hyphenated PDF line breaks.
- `text_splitter.py` splits with `RecursiveCharacterTextSplitter` (default `chunk_size=650`, `chunk_overlap=120`) while keeping page numbers and `source_location`.

### 5. Embeddings & Dual Vector Storage (`src/embeddings/`, `src/vectorstore/`, `src/retrieval/`)
- `EmbeddingModel` produces L2-normalized 384-dim `float32` vectors using `sentence-transformers/all-MiniLM-L6-v2`.
- **`PgVectorStore`** (`pgvector` 0.8.2 in `extensions` schema):
  - Tracks fine-grained ingestion stages in `document_processing_jobs` while keeping `documents.status` strictly within `uploaded | processing | ready | failed`.
  - Performs idempotent re-indexing by deleting previous document chunks (cascading embeddings) before batched inserts, with rollback on failure.
  - Retrieves via `public.match_document_chunks(...)` (`SECURITY INVOKER`, `SET search_path = public, extensions`, transaction-local `hnsw.iterative_scan = 'relaxed_order'`, `auth.uid()` enforcement, `expected_model` filtering, optional `filter_document_ids`).
- **`FAISSVectorStore`** (local fallback): `IndexFlatIP` + `chunks.json` under `data/users/<user_id>/vector_db/`.

### 6. Prompting & Dual LLM Layer (`src/llm/`)
- `prompt_templates.py` wraps retrieved chunks inside `<untrusted_document_context>` tags with strict passive-data instructions against indirect prompt injection.
- `GeminiClient` wraps Google's official `google-genai` SDK with `vertexai=False`, an explicit free-tier Flash allowlist (`gemini-3.5-flash-lite` default), live `models.list()` status checks, API-key redaction, and safe error classification.
- `OllamaClient` provides local `/api/chat` streaming fallback (`llama3.2:3b`).

### 7. Evaluation (`src/evaluation/`)
- Runs the 12-question dataset through `RAGPipeline.ask()`, computing Retrieval Hit Rate, Keyword Coverage, Token F1, and Grounding Score (transparently reporting `Retrieval Only` when the LLM is unavailable).
- Records summaries to `public.evaluation_runs` (Supabase) or SQLite depending on active backend.
