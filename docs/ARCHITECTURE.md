# NexaDocs Architecture

NexaDocs uses a **two-project Vercel-only architecture** built from the same `main` branch of `https://github.com/prathyushcm/NexaDocs`, reusing a single existing **Supabase** project and the **Google Gemini API (Free Tier)**. The original Python/Streamlit application remains in the repository root as a local fallback.

> For historical Streamlit-only architecture diagrams, see [LEGACY_STREAMLIT_ARCHITECTURE.md](LEGACY_STREAMLIT_ARCHITECTURE.md) and [workflow.md](workflow.md).

---

## 1. System Topology

```mermaid
flowchart TB
    subgraph Client["Client Browser"]
        UI["NexaDocs Web UI\n(https://rag-nexadocs.vercel.app)"]
    end

    subgraph VercelA["Vercel Project A — web/ (Next.js 16)"]
        Proxy["src/proxy.ts\n(SSR Cookie Refresh + Auth Guards)"]
        Pages["18 App Router Pages\n(Public, Auth, Protected Workspace)"]
        API["14 API Routes + 2 Auth Routes\n(Node.js Runtime, CSRF + Rate Limit)"]
    end

    subgraph VercelB["Vercel Project B — services/embedding_service/"]
        FastAPI["FastAPI + ONNX Runtime FP32\n(Python 3.12, main:app)"]
        TmpCache[("/tmp/nexadocs_onnx\n86.7 MB Ephemeral Cache")]
    end

    subgraph Supabase["Existing Supabase Project"]
        Auth["Supabase Auth\n(PKCE + token_hash)"]
        Storage[("Private Storage\nnexadocs-files")]
        PG[("PostgreSQL + pgvector\nextensions.vector(384)\nFORCE RLS")]
    end

    Gemini["Google Gemini API\n(Free Tier Flash Allowlist)"]
    SMTP["Optional SMTP Server"]

    UI -->|"HTTPS"| Proxy --> Pages
    UI -->|"Direct Signed Upload\n(PDF/TXT <= 50 MB)"| Storage
    Pages --> API
    API -->|"User JWT (RLS)"| Auth
    API -->|"User JWT (RLS)"| PG
    API -->|"Signed Download / Delete"| Storage
    API -->|"POST /embed + Bearer Secret"| FastAPI
    FastAPI --> TmpCache
    API -->|"NDJSON Stream"| Gemini
    API -->|"Optional Support Email"| SMTP
```

---

## 2. Document Ingestion Workflow

```mermaid
sequenceDiagram
    participant U as Browser
    participant W as Project A (web/)
    participant S as Supabase Storage
    participant D as Supabase PostgreSQL
    participant E as Project B (ONNX API)

    U->>W: POST /api/documents/upload-url
    W->>W: Validate ext, size <= 50 MB, filename, auth
    W-->>U: Signed upload URL (<user_id>/<unique_name>)
    U->>S: PUT PDF/TXT directly to private bucket
    U->>W: POST /api/documents/[id]/process
    W->>S: Download bytes & verify PDF magic bytes / TXT safety
    W->>W: SHA-256 hash, extract text (unpdf / TXT), NFKC clean, chunk (650/120)
    W->>D: Insert document_chunks & track document_processing_jobs
    W->>E: POST /embed (Bearer secret, batches <= 32)
    E->>E: Micro-batch 8 ONNX FP32 -> 384-dim L2-normalized vectors
    E-->>W: { model, dimension: 384, embeddings }
    W->>D: Store vectors in document_embeddings & mark document ready
```

---

## 3. Question Answering (RAG) Workflow

```mermaid
sequenceDiagram
    participant U as Browser (/chat)
    participant W as Project A (/api/chat)
    participant E as Project B (ONNX API)
    participant D as Supabase pgvector RPC
    participant G as Google Gemini API

    U->>W: POST /api/chat (question, conversationId, docFilter)
    W->>W: Verify same-origin, auth JWT, rate limit
    W->>D: Load last 6 owned messages from chat_messages
    W->>E: POST /embed (input_type: "query")
    E-->>W: 384-dim L2-normalized query vector
    W->>D: match_document_chunks(vector, top_k, min_sim, model, filter_ids)
    D-->>W: Top-K user-owned chunks (RLS enforced)
    W->>W: Wrap chunks in <untrusted_document_context> + strict citation rules
    W->>G: generateContentStream (vertexai: false, Flash allowlist)
    G-->>W: Streamed response tokens
    W-->>U: NDJSON stream (metadata/citations + token deltas + done)
    W->>D: Persist assistant answer + citations to chat_messages
```

---

## 4. Key Architectural Decisions

- **Why two Vercel projects instead of one:** Next.js runs on Node.js while ONNX Runtime runs on Python `3.12`. Separating `web/` and `services/embedding_service/` keeps the frontend bundle lean, deploys independently from `main`, and avoids bundling Python wheels inside Next.js serverless functions.
- **Why ONNX FP32 instead of PyTorch on Vercel:** PyTorch + `sentence-transformers` requires multi-GB wheels and `~1.2–1.32 GB` committed RAM locally. ONNX Runtime FP32 (`all-MiniLM-L6-v2`) stays at `~154 MB` estimated transitive deps and `~192–228 MB` RSS in local Windows benchmarks with exact `1.000000` cosine parity vs PyTorch.
- **Why `/tmp/nexadocs_onnx` caching:** Model weights (`86.7 MB`) are excluded from Git and the function bundle; they download once per cold container into Vercel's `500 MB` writable `/tmp` directory with SHA-256 verification and remain cached in module memory across warm invocations.
- **Why `cacheComponents: false` & `partialPrefetching: false`:** Configured in `web/next.config.ts` so React never retains unmounted private user state across sign-outs or account switches.
- **Legacy fallback preservation:** `app.py` and `src/` remain intact in the root for offline/local Streamlit usage (`SQLite` + `FAISS` + `Ollama`).
