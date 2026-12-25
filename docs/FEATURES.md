# NexaDocs Features

This document reflects the features actually implemented in `web/` and `services/embedding_service/`, plus honest current limitations.

## 1. Authentication & Account Flow
- Email/password registration and sign-in via Supabase Auth (`@supabase/ssr` HTTP-only cookies).
- Email confirmation and password recovery via `/auth/callback` (handles both PKCE `?code=` and `?token_hash=&type=signup|email|recovery`, stripping tokens immediately on redirect).
- Forgot-password and reset-password flows (`/forgot-password`, `/reset-password`).
- CSRF-safe `POST /auth/signout`.
- Route protection via `web/src/proxy.ts` and server-side `requirePageUser()` / `requireApiUser()` (`supabase.auth.getUser()`).
- Automatic idempotent `public.profiles` bootstrap and policy-acceptance metadata sync.

## 2. Document Management & Vault (`/documents`)
- Drag-and-drop and file-picker upload for `.pdf` and `.txt` files up to `50 MB` using direct Supabase signed upload URLs.
- Extension allowlist, filename sanitization, PDF magic-byte check, and binary/executable rejection for TXT files.
- SHA-256 duplicate detection and orphaned-upload cleanup on error.
- Re-indexing flow with chunk backup/restore logic on transient database failures.
- Processing stage tracking via `document_processing_jobs`.
- Starter AI/ML sample corpus endpoint (`/api/documents/samples`).
- Secure owner-scoped document listing, signed downloads (`/api/documents/[id]/download`), and deletion (Storage object + metadata).

## 3. Grounded RAG Chat Workspace (`/chat`)
- Multi-turn persistent conversations (`chat_conversations`, `chat_messages`).
- Document-scoped filtering, New Chat, conversation switching, and deletion.
- Bounded conversation history (last `6` owned messages framed as passive untrusted data).
- Retrieved chunk isolation inside `<untrusted_document_context>` with strict grounding/citation instructions.
- Real-time NDJSON streaming from Google Gemini Free Tier Flash allowlist with a client Stop/Abort button.
- Source citations displaying document name, page number, chunk ID, similarity score, and expandable excerpt.

## 4. Knowledge Base (`/knowledge-base`)
- Search and filter indexed user documents.
- Preview document metadata, page/chunk counts, and indexed chunk excerpts.

## 5. Evaluation Workspace (`/evaluation`)
- Existing-document selector showing real `num_pages`, `num_chunks`, `embedding_count`, and latest job stage.
- Three modes: full grounded evaluation, custom Q&A evaluation, and retrieval-only check (`retrieval_check` intentionally returns `null` for LLM classification metrics rather than fabricating scores).
- Metrics calculated from real outputs: Retrieval Hit Rate, Keyword Coverage, Token F1, Grounding Score, and `Precision` / `Recall` / `F1-Score` / `Accuracy` / 2×2 Confusion Matrix when labeled ground-truth items apply.
- Four responsive SVG/CSS charts (`EvaluationCharts.tsx`) with honest empty states when no evaluation runs exist.
- JSON report export and clickable saved run history (`evaluation_runs`).

## 6. Settings, Help, Legal & Support
- **Settings (`/settings`, 5 tabs):** `Profile`, `Preferences` (`top_k`, `min_similarity_score`, `chunk_size`, `chunk_overlap`, theme), `Security`, `Legal and Policies` (explicit versioned acceptance storing UTC timestamps), and non-executing `Account Deletion` notice.
- **Public Info Pages:** Landing (`/`), About (`/about`), Help Center (`/help`), FAQ (`/faq`), Privacy Policy (`/privacy`), Terms of Service (`/terms`), Data Deletion (`/data-deletion`), and Contact & Support (`/contact`).
- **Support Tickets:** Saves to `support_tickets` (minimal returning, honeypot, rate limiting) and optionally sends SMTP email via `nodemailer` with the receiving email address strictly hidden from the UI.
- **Theme:** Dark/Light luxury gold design system persisted cleanly.

## 7. Legacy Streamlit Fallback (`app.py`, `src/`)
- Retains full local fallback support using SQLite (`scrypt`), per-user local FAISS indexes, `sentence-transformers`, and optional Ollama (`llama3.2:3b`).

## 8. Known Honest Limitations
- **Full self-service Supabase Auth account deletion** is **not implemented** from user-JWT routes (requires a privileged server-side endpoint holding `service_role`).
- **Scanned/image-only PDFs** without embedded text layers are not OCR'd.
- **In-memory rate limiting** operates per serverless instance rather than globally across instances.
- **Support email delivery** requires configuring `SUPPORT_EMAIL` and `SMTP_*` variables; otherwise tickets are saved cleanly with a neutral unavailable message.
- **Gemini Free Tier** applies vendor quotas and free-tier data-usage terms.
