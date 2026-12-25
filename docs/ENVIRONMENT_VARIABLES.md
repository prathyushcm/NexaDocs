# Environment Variables Reference

**Security rule:** Use placeholders in templates only. Never commit `.env`, `.env.local`, or `.streamlit/secrets.toml`. Never prefix secret variables with `NEXT_PUBLIC_`. Never put a Supabase `service_role` or `sb_secret_` key in browser/frontend variables.

Templates:
- Next.js (`web/`): [../web/.env.example](../web/.env.example)
- Legacy Streamlit (root): [../.env.example](../.env.example)

---

## 1. Vercel Project A — Frontend (`web/`)

### Public (Browser-Safe)
| Variable | Required | Default / Placeholder | Purpose |
| --- | --- | --- | --- |
| `NEXT_PUBLIC_SUPABASE_URL` | **Yes** | `https://YOUR_PROJECT_REF.supabase.co` | Existing Supabase project URL |
| `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | **Yes** | `YOUR_SUPABASE_PUBLISHABLE_OR_ANON_KEY` | Public publishable/anon key (refuses `service_role`/`sb_secret_`) |
| `NEXT_PUBLIC_SUPABASE_STORAGE_BUCKET` | **Yes** | `nexadocs-files` | Existing private Storage bucket |
| `NEXT_PUBLIC_APP_URL` | **Yes** | `http://localhost:3000` (local) / `https://rag-nexadocs.vercel.app` (prod) | Canonical app origin fallback for callback URLs |
| `NEXT_PUBLIC_PRIVACY_POLICY_VERSION` | Optional | `1.0.0` | Version tag stored with policy acceptances |

### Server-Only AI / Embedding Integration
| Variable | Required | Default / Example | Purpose |
| --- | --- | --- | --- |
| `GEMINI_API_KEY` | **Yes (LLM/Eval)** | `YOUR_GEMINI_API_KEY` | Free-tier Google AI Studio API key (`vertexai: false`) |
| `GEMINI_MODEL` | Optional | `gemini-3.5-flash-lite` | Must be in allowlist: `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3.6-flash`, `gemini-3.8-flash` |
| `GEMINI_TIMEOUT_SECONDS` | Optional | `60` | Clamped `5`–`300` s |
| `GEMINI_MAX_OUTPUT_TOKENS` | Optional | `1024` | Max tokens per response |
| `LLM_TEMPERATURE` | Optional | `0.1` | Generation temperature |
| `EMBEDDING_SERVICE_URL` | **Yes (RAG)** | `https://nexa-docs-seven.vercel.app` (prod) | Base HTTPS URL of Project B (no trailing slash) |
| `EMBEDDING_SERVICE_SECRET` | **Yes (RAG)** | `YOUR_RANDOM_32_BYTE_SHARED_SECRET` | Shared Bearer secret matching Project B |

### Server-Only Ingestion & Retrieval Defaults
| Variable | Default | Purpose |
| --- | --- | --- |
| `MAX_FILE_SIZE_MB` | `50` | Upload size limit |
| `CHUNK_SIZE` | `650` | Default character chunk length (`200`–`2000`) |
| `CHUNK_OVERLAP` | `120` | Default overlap between consecutive chunks |
| `TOP_K` | `4` | Default retrieved chunks (`1`–`12`) |
| `MIN_SIMILARITY_SCORE` | `0.0` | Default cosine similarity threshold (`0.0`–`1.0`) |

### Server-Only Contact & Support Email (Optional, Hidden From UI)
| Variable | Default | Purpose |
| --- | --- | --- |
| `SUPPORT_EMAIL` | *(unset)* | Destination mailbox (never rendered in UI/logs; placeholders rejected) |
| `SMTP_HOST` | *(unset)* | SMTP server host |
| `SMTP_PORT` | `587` | Port `465` forces implicit SSL/TLS; `587` uses STARTTLS |
| `SMTP_USERNAME` | *(unset)* | SMTP auth username |
| `SMTP_PASSWORD` | *(unset)* | SMTP auth password / app password |
| `SMTP_FROM_EMAIL` | *(falls back to username)* | Verified sender email |
| `SMTP_USE_TLS` | `true` | STARTTLS toggle for non-465 ports |

---

## 2. Vercel Project B — Embedding API (`services/embedding_service/`)

| Variable | Required | Default | Purpose |
| --- | --- | --- | --- |
| `EMBEDDING_SERVICE_SECRET` | **Yes** | *(none — `503` if unset)* | Constant-time Bearer auth token matching Project A |
| `EMBEDDING_BACKEND` | Recommended | `onnxruntime` when `VERCEL=1`; `sentence_transformers` locally | Backend selection |
| `EMBEDDING_MODEL_NAME` | Optional | `all-MiniLM-L6-v2` | Model label reported in responses |
| `EMBEDDING_MODEL_CACHE_DIR` | Optional | `/tmp/nexadocs_onnx` when `VERCEL=1`; `~/.cache/nexadocs_onnx` locally | Writable cache dir outside Git |
| `EMBEDDING_ONNX_MODEL_PATH` | Optional | *(unset)* | Explicit local `model.onnx` override (must pair with tokenizer path) |
| `EMBEDDING_ONNX_TOKENIZER_PATH` | Optional | *(unset)* | Explicit local `tokenizer.json` override |
| `EMBEDDING_HF_REPO_ID` | Optional | `sentence-transformers/all-MiniLM-L6-v2` | Hugging Face source repo |
| `EMBEDDING_HF_REVISION` | Optional | `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` | Pinned verified commit |
| `EMBEDDING_EXPECTED_ONNX_SHA256` | Optional | Pinned SHA-256 (default model) | Build/download integrity check |
| `EMBEDDING_EXPECTED_TOKENIZER_SHA256` | Optional | Pinned SHA-256 (default model) | Build/download integrity check |
| `EMBEDDING_MAX_BATCH_SIZE` | Optional | `64` | Maximum texts per `/embed` call |
| `EMBEDDING_MICRO_BATCH_SIZE` | Optional | `8` | ONNX micro-batch cap (`1`–`64`) bounding activation RAM |
| `EMBEDDING_MAX_SEQ_LENGTH` | Optional | `256` | Token truncation length (`16`–`512`) |
| `EMBEDDING_MAX_TEXT_CHARS` | Optional | `8192` | Max characters per input string |
| `EMBEDDING_RATE_LIMIT_PER_MINUTE` | Optional | `120` | Per-IP sliding window per instance |
| `EMBEDDING_INTRA_OP_THREADS` / `EMBEDDING_INTER_OP_THREADS` | Optional | `1` / `1` | CPU thread pool limits |
| `EMBEDDING_ORT_ENABLE_ARENA` | Optional | `false` | Disables ORT CPU memory arena & pattern cache |
| `EMBEDDING_PRELOAD` | Optional | `false` | Lazy load on first `/embed` so `/health` responds immediately |
| `PORT` | Optional (local/Docker) | `7860` (Docker) / `8001` (`run_local.py`) | HTTP bind port (unused on Vercel Python runtime) |

---

## 3. Legacy Streamlit Fallback (Root `.env` / `.streamlit/secrets.toml`)

See [../.env.example](../.env.example) and [SETUP.md](SETUP.md) for root variables (`SUPABASE_URL`, `SUPABASE_KEY`, `SUPABASE_STORAGE_BUCKET`, `AUTH_BACKEND`, `VECTOR_BACKEND`, `LLM_BACKEND`, `OLLAMA_BASE_URL`, `APP_BASE_URL`, etc.).
