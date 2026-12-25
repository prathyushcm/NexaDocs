# NexaDocs — Production Setup & Deployment Guide

> **Architecture note:** NexaDocs supports **Supabase Auth + private Storage (`nexadocs-files`) + PostgreSQL `pgvector` + Google Gemini API (Free Tier)** as well as local fallback (**SQLite + FAISS + Ollama**). See [SETUP.md](SETUP.md) for step-by-step local setup and [LEGACY_STREAMLIT_ARCHITECTURE.md](LEGACY_STREAMLIT_ARCHITECTURE.md) for the full diagram.

---

## 1. Environment Separation (Dev / Staging / Production)

Use separate projects, databases, storage buckets, and secret stores for each environment:

| Environment | Auth & Vector DB | Storage | LLM Provider |
| --- | --- | --- | --- |
| `development` | Local SQLite/FAISS or dev Supabase (`pgvector`) | Local `data/users/<user_id>/` or dev `nexadocs-files` | Gemini Free Tier or local Ollama (`http://localhost:11434`) |
| `staging` | Dedicated Supabase staging project (`pgvector`) | Private bucket `nexadocs-files` | Gemini API or staging remote LLM endpoint |
| `production` | Dedicated Supabase production project (`pgvector` + PITR) | Private bucket `nexadocs-files` | Gemini API or hosted remote LLM server |

Never reuse production keys or credentials in development or commit `.env` / `.streamlit/secrets.toml` to Git.

---

## 2. Supabase Project Setup & SQL Migrations

1. Create separate **staging** and **production** projects at Supabase.
2. In **Authentication → Providers → Email**:
   - Enable **Confirm email** (email verification).
   - Configure a custom production **SMTP** provider (Supabase's default SMTP is rate-limited).
   - Set **Minimum password length** to `8+` (10–12 recommended for production).
3. In **Authentication → URL Configuration**:
   - Set **Site URL** and **Redirect URLs** to your HTTPS domain (`https://<your-domain>`), matching `APP_BASE_URL`.
4. In **Authentication → Email Templates → Reset Password**, use server-side `token_hash` verification (no tokens in URL fragments):
   ```text
   {{ .SiteURL }}/?token_hash={{ .TokenHash }}&type=recovery
   ```
5. Review and apply the SQL migrations in order via the Supabase SQL Editor:
   - **Fresh database**: `001_initial_schema.sql` → `002_rls_and_storage.sql` (note: verify `vector` schema placement and `documents.status` constraints before enabling `pgvector` RPCs).
   - **Existing dashboard database** (with `profiles`, `documents`, and private bucket `nexadocs-files` already created):
     1. `supabase/migrations/003_incremental_local_alignment.sql` — adds missing profile preference columns and `policy_acceptances`, `support_tickets`, `chat_conversations`, `chat_messages`, `evaluation_runs` with `FORCE ROW LEVEL SECURITY` (`auth.uid() = user_id`).
     2. `supabase/migrations/004_pgvector_cloud_rag.sql` — adds `documents` metadata columns, `document_processing_jobs`, `document_chunks`, `document_embeddings` (`extensions.vector(384)` HNSW cosine), composite tenant-safe FKs, RLS policies, and hardened `public.match_document_chunks()` RPC (`SECURITY INVOKER`).
6. Confirm bucket **`nexadocs-files`** is **private** (`public = false`, 50 MB max, PDF/TXT only).
7. **Never** expose `SUPABASE_SERVICE_ROLE_KEY` or `sb_secret_` keys to Streamlit/browser code. Use only the public publishable / anon key with user JWTs and RLS.

---

## 3. Cloud LLM & Embedding Considerations

- **Google Gemini Free Tier** (`LLM_BACKEND=gemini`): Requires `GEMINI_API_KEY` in platform secrets. NexaDocs enforces `vertexai=False` and a free-tier Flash allowlist (`gemini-3.5-flash-lite` default). *Privacy note:* Free-tier prompts/chunks may be used by Google to improve models; do not send regulated/confidential data over a free-tier API.
- **Self-hosted / Remote Ollama** (`LLM_BACKEND=ollama`): `OLLAMA_BASE_URL` **must not** point to `localhost` in cloud production unless Ollama runs inside the same private VPC/network. Protect any remote Ollama endpoint behind HTTPS + auth.
- **Embeddings memory note**: `sentence-transformers` + PyTorch loads `all-MiniLM-L6-v2` (~400–600 MB RAM). On platforms with strict 1 GB RAM limits (e.g., some free tiers), consider offloading embeddings to a remote TEI / inference endpoint.

---

## 4. HTTPS, Cookies, Security Headers & Rate Limiting

Native Streamlit cannot emit custom `HttpOnly; Secure; SameSite=Lax` HTTP cookies or strict CSP headers directly from Python. Place a reverse proxy (Caddy, Nginx, Cloudflare, or FastAPI BFF) in front of the app to enforce:

- **HTTPS redirect & HSTS**: `Strict-Transport-Security: max-age=31536000; includeSubDomains`
- **Framing & MIME headers**: `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `X-Frame-Options: DENY`
- **Rate limiting** on sign-in, sign-up, password reset, support form, and upload endpoints
- **HttpOnly / Secure / SameSite=Lax session cookies** managed by an auth proxy / FastAPI backend if migrating off Streamlit's in-app session gate

---

## 5. Persistent Storage, Backups & Recovery

- **Local/Container FAISS mode**: Mount a persistent encrypted volume at `DOCURAG_DATA_DIR` (e.g., `/app/storage`) so `docurag_auth.db` and `users/<user_id>/` survive restarts.
- **Hosted Supabase mode**: Enable daily automated backups and Point-in-Time Recovery (PITR) for PostgreSQL.
- **Account deletion**: Full deletion of a Supabase Auth account requires a server-side Edge Function holding the `service_role` key. NexaDocs intentionally refuses to fake Auth deletion from the frontend.
- **Recovery drill**: Periodically restore a backup into a staging database and verify row counts, `documents` → `storage.objects` parity, and RLS enforcement before relying on backups for DR.
- **Backup retention disclosure**: Active records delete immediately; immutable backups expire according to your provider's retention window. Update the Privacy Policy wording to match your exact retention period.

---

## 6. Monitoring & Security Logging

- Probe `/_stcore/health` (container `HEALTHCHECK` included in `Dockerfile`).
- Collect structured logs in your hosting platform's log aggregator (exclude request bodies, passwords, tokens, document text, and API keys).
- Monitor: failed login spikes, `account_deletion_audit` entries, `support_tickets` volume, Gemini quota/429 or LLM timeout rates, storage quota, and PostgreSQL CPU/disk usage.
- Run `pip-audit` or `safety check` in CI against `requirements.txt` before every production release.

---

## 7. Pre-Launch Owner Checklist

- [ ] Replace placeholders in `.env` / platform secrets: `OPERATOR_NAME`, `SUPPORT_EMAIL`, `LEGAL_JURISDICTION`, `APP_BASE_URL`.
- [ ] Have Privacy Policy and Terms of Service reviewed by qualified legal counsel (reflecting actual cloud LLM/storage processors).
- [ ] Provision Supabase staging & production projects and verify `001`–`004` migrations match your live schema.
- [ ] Run two-account RLS verification against the live Supabase project (`SELECT`, `INSERT`, `UPDATE`, `DELETE`, `match_document_chunks`, and Storage download/delete denied across users).
- [ ] Enable email verification, custom SMTP, and `token_hash` password reset template in Supabase Auth.
- [ ] Configure `GEMINI_API_KEY` (with privacy notice acknowledged) or a remotely reachable private LLM endpoint.
- [ ] Deploy behind HTTPS reverse proxy with security headers and rate limiting.
- [ ] Enable encrypted volume / PITR backups and alert rules.
