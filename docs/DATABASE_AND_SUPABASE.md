# Database & Supabase Integration

NexaDocs reuses a **single existing Supabase project** for authentication, PostgreSQL metadata, `pgvector` semantic search, and private file storage. Do **not** re-run migrations destructively against an active database.

## 1. Migrations (`supabase/migrations/`)

| File | Role |
| --- | --- |
| `001_initial_schema.sql` | Base schema for fresh databases (`11` tables + initial `match_document_chunks` RPC) |
| `002_rls_and_storage.sql` | Row Level Security policies and Storage policies for fresh databases |
| `003_incremental_local_alignment.sql` | Additive alignment for existing dashboard DBs (`profiles` preference columns, `policy_acceptances`, `support_tickets`, `chat_conversations`, `chat_messages`, `evaluation_runs`, `FORCE RLS`) |
| `004_pgvector_cloud_rag.sql` | Additive Cloud RAG schema: extends `documents`, adds `document_processing_jobs`, `document_chunks`, `document_embeddings` (`extensions.vector(384)` HNSW cosine), composite tenant-safe FKs, RLS policies, and hardened `public.match_document_chunks()` RPC (`SECURITY INVOKER`) |

## 2. Tables & Ownership Model

| Table | Ownership Scope | Purpose |
| --- | --- | --- |
| `public.profiles` | `auth.uid() = id` | User display name, email, onboarding flag, theme, RAG defaults |
| `public.documents` | `auth.uid() = user_id` | Uploaded file metadata, `storage_path`, SHA-256 hash, page/chunk counts, status (`uploaded`, `processing`, `ready`, `failed`) |
| `public.document_processing_jobs` | `auth.uid() = user_id` | Ingestion stage tracking per document |
| `public.document_chunks` | `auth.uid() = user_id` | Cleaned text chunks with page/chunk metadata |
| `public.document_embeddings` | `auth.uid() = user_id` | `extensions.vector(384)` normalized embeddings (`CHECK (embedding_dim = 384)`) |
| `public.chat_conversations` | `auth.uid() = user_id` | Conversation headers per user |
| `public.chat_messages` | `auth.uid() = user_id` | User/assistant messages and citations |
| `public.evaluation_runs` | `auth.uid() = user_id` | Saved evaluation summaries and per-question results |
| `public.support_tickets` | `auth.uid() = user_id` *(plus anon insert when `user_id IS NULL`)* | Contact & Support requests (minimal returning on insert) |
| `public.policy_acceptances` | `auth.uid() = user_id` | Versioned Privacy Policy / Terms acceptance timestamps |
| `public.account_deletion_audit` | Server-only / restricted | Hashed audit records (defined in `001_initial_schema.sql`) |

## 3. Vector Retrieval RPC (`public.match_document_chunks`)
Arguments passed by Next.js `/api/chat` and `/api/evaluate`:
- `query_embedding` (`vector(384)`, L2-normalized)
- `match_count` (`top_k`)
- `min_similarity`
- `expected_model` (`all-MiniLM-L6-v2`)
- `filter_document_ids` (optional document UUID array)

Enforces `SECURITY INVOKER` + `FORCE ROW LEVEL SECURITY`, so queries only ever search the authenticated user's own vectors.

## 4. Private Storage Bucket (`nexadocs-files`)
- **Public access:** `false` (private).
- **Object layout:** `<user_id>/<unique_filename>` (enforced by Storage RLS policies).
- **Upload flow:** Browser obtains a short-lived signed upload URL from `POST /api/documents/upload-url`, uploads directly (up to `50 MB`), then triggers `POST /api/documents/[id]/process`.
- **Download / Delete:** Server verifies auth and ownership before issuing signed download URLs or deleting objects + DB rows.

## 5. Auth URL Configuration
In **Supabase Dashboard → Authentication → URL Configuration**:
- Production Site URL: `https://rag-nexadocs.vercel.app`
- Redirect URLs: `https://rag-nexadocs.vercel.app/auth/callback` and `http://localhost:3000/auth/callback`
