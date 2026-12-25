# Security & Privacy

This document summarizes the **implemented** security controls in NexaDocs (`web/` and `services/embedding_service/`). For the earlier Streamlit OWASP review, see [SECURITY_AND_ARCHITECTURE.md](SECURITY_AND_ARCHITECTURE.md).

## 1. Authentication & Session Security
- `@supabase/ssr` manages HTTP-only cookie sessions with server-side `supabase.auth.getUser()` checks in `web/src/proxy.ts`, `requirePageUser()`, and `requireApiUser()`.
- `/auth/callback` validates `?code=` (PKCE) and `?token_hash=&type=signup|email|recovery`, sanitizes redirect targets via `sanitizeRedirectPath()` (blocks open redirects), and strips verification parameters immediately.
- `web/next.config.ts` disables `cacheComponents` and `partialPrefetching` so unmounted React state is never retained across sign-outs or account switches.

## 2. Multi-User Authorization & Key Safety
- Every Supabase table query, `match_document_chunks()` call, and Storage operation uses the authenticated user's JWT under `FORCE ROW LEVEL SECURITY`.
- `getPublicSupabaseConfig()` in `web/src/lib/supabase/env.ts` **refuses to start** if a `service_role` JWT or `sb_secret_` key is supplied in `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`.
- Database errors are sanitized by `web/src/lib/db/errors.ts` before returning to clients (never leaks tokens, passwords, or raw SQL).

## 3. Web & API Hardening
- **CSRF protection:** `verifySameOrigin()` (`web/src/lib/security/origin.ts`) blocks `Sec-Fetch-Site: cross-site` and mismatched `Origin` headers on cookie-authenticated mutations.
- **Security headers (`web/next.config.ts`):** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`.
- **Rate limiting:** Per-instance sliding-window limits exist in both Next.js (`web/src/lib/security/rate-limit.ts`) and FastAPI (`services/embedding_service/main.py`).
- **Embedding API auth:** `POST /embed` requires `Authorization: Bearer <EMBEDDING_SERVICE_SECRET>` verified via constant-time `hmac.compare_digest` (`503` if unset, `401` if invalid). `docs_url` and `redoc_url` are disabled.

## 4. Upload, Model & LLM Safety
- **Upload checks:** `.pdf`/`.txt` allowlist, `50 MB` limit, filename sanitization, path traversal guard, PDF `%PDF-` magic-byte check, and binary/executable rejection for TXT files.
- **Model integrity:** `download_onnx_model.py` enforces HTTPS-only URLs and verifies pinned SHA-256 checksums for `onnx/model.onnx` and `tokenizer.json`.
- **Prompt-injection framing:** Retrieved chunks and bounded prior conversation history (`last 6 messages`) are wrapped in `<untrusted_document_context>` / `<conversation_history>` passive-data blocks.
- **Gemini Free Tier guard:** Enforces `vertexai: false` and a verified Flash model allowlist so requests never silently switch to paid models; API keys are redacted on error.
- **Support email privacy:** `SUPPORT_EMAIL` and SMTP credentials stay server-side only and are never rendered in the UI or logs.

## 5. Secrets & Repository Hygiene
- `.gitignore` and `web/.gitignore` exclude `.env`, `.env.*` (except `.env.example`), `.streamlit/secrets.toml`, `*.db*`, `*.faiss`, `*.onnx`, `model_cache/`, `data/`, `node_modules/`, `.next/`, `venv/`, and `NexaDocs_Backup/`.

## 6. Known Security / Privacy Limitations
- Self-service full Supabase Auth account deletion is **not implemented** from user-JWT routes (requires a privileged backend holding `service_role`).
- Free-tier Gemini API data usage policies apply — avoid submitting sensitive/regulated documents when using a free-tier key.
- In-memory rate limiters do not share state across multiple serverless instances.
- Extracted chunks and chat messages are protected by Supabase infrastructure encryption and RLS rather than client-side end-to-end encryption.
