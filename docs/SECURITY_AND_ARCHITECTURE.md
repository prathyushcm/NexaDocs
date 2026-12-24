# NexaDocs — Production Architecture & Security Review

## Updated Target Production Architecture

```mermaid
flowchart LR
    U["Browser / Mobile User"] -->|"HTTPS + Security Headers"| PX["TLS Reverse Proxy / API Gateway\n(Rate Limit, HSTS, CSP, HttpOnly Cookies)"]
    PX --> FE["NexaDocs Web App\n(Streamlit UI / Future Web Client)"]
    FE -->|"Server-side JWT"| AUTH["Supabase Auth\n(Email Verify, Reset, Sessions)"]
    FE -->|"Authenticated Requests"| API["Hosted RAG Backend\n(FastAPI / Service Layer)"]
    API -->|"RLS + auth.uid()"| DB[("Supabase PostgreSQL + pgvector\n(11 Central Tables)")]
    API -->|"Owner-scoped Path"| ST["Supabase Private Storage\n(nexadocs-documents, public=false)"]
    API -->|"Untrusted-Data Framed Prompt"| LLM["Remote LLM Service\n(Hosted Ollama VPC / Approved API)"]
    FE -->|"Validated Ticket"| DB
```

### Current Local Runtime vs. Target Production Runtime
- **Currently active in repo**: Local SQLite (`docurag_auth.db`) with `scrypt` password hashes, SHA-256 session tokens, login rate limiting, `policy_acceptances`, `support_tickets`, `security_events`, `account_deletion_audit`, `evaluation_runs`, isolated per-user FAISS `IndexFlatIP` under `data/users/<user_id>/`, shared `all-MiniLM-L6-v2` embeddings, and `OLLAMA_BASE_URL`.
- **Ready to deploy when provisioned**: `supabase/migrations/001_initial_schema.sql` + `002_rls_and_storage.sql` for central multi-user PostgreSQL, `pgvector`, RLS, and private Storage.

---

## OWASP ASVS / Web Security Review

| Area | Status in Repo | Notes / Owner Action |
| --- | --- | --- |
| Password Hashing | **Implemented** | Salted `scrypt(n=16384, r=8, p=1)` + `hmac.compare_digest` in `src/auth/auth_service.py`. |
| Session Token Storage | **Implemented (with limit)** | Opaque 32-byte token; only SHA-256 hash stored in SQLite. **Limit:** Native Streamlit cannot set `HttpOnly; Secure; SameSite=Lax` cookies; add auth proxy/FastAPI for production. |
| Email Verification & Password Reset | **Planned (Supabase SQL ready)** | Requires owner-provisioned Supabase Auth + custom SMTP. Not active in local SQLite mode. |
| Login Rate Limiting / Brute Force | **Implemented** | 5 failed attempts per email trigger a 15-minute cooldown persisted in `auth_attempts`. |
| Two-User Data Isolation | **Implemented & Tested** | Local mode isolates FAISS/docs/eval under validated `^usr_[a-f0-9]{16}$` paths; Supabase SQL enforces `FORCE ROW LEVEL SECURITY` on `auth.uid()`. |
| SQL Injection Prevention | **Implemented** | Parameterized `?` queries everywhere in SQLite and typed PostgreSQL RPC parameters. |
| XSS Prevention | **Implemented** | All dynamic user/document/source values passed through `html.escape()` (`esc()`) before rendering HTML fragments. |
| CSRF Protection | **Partial** | Streamlit `enableXsrfProtection = true` in `.streamlit/config.toml`; verify same-site cookies at proxy layer in production. |
| Upload Security & Content Validation | **Implemented** | Enforces `.pdf`/`.txt` allowlist, 50 MB limit, non-emptiness, safe filename sanitization, PDF `%PDF-` magic-byte check, and rejection of executable headers / NUL-byte binaries disguised as `.txt`. |
| Prompt-Injection Defense | **Implemented** | `src/llm/prompt_templates.py` wraps retrieved text in `<untrusted_document_context>` and instructs the LLM never to follow instructions embedded inside uploaded documents. |
| Secret Management | **Implemented** | Loaded via environment variables; zero secrets hardcoded; service-role key marked server-only. |
| Security & Deletion Audit Logging | **Implemented** | `security_events` & `account_deletion_audit` store event metadata + hashed actor reference only (zero passwords, tokens, document text, or API keys). |
| Contact Form Anti-Spam | **Implemented** | Honeypot field, email/length validation, and 5 tickets/hour per-email rate limit. |
| Encryption at Rest (Docs/Chat) | **Host-dependent** | Application does **not** encrypt extracted document text or chat messages in SQLite/FAISS. Enable encrypted volumes / Supabase disk encryption. |
| Security Headers & HTTPS | **Requires Reverse Proxy** | Configure HSTS, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and TLS termination at hosting ingress. |
| Dependency Vulnerability Scan | **Requires Online CI** | Run `pip-audit` in online CI against `requirements.txt` (sandbox has no network access). |

---

## Incident & Breach Handling Runbook

1. **Contain**: Revoke compromised sessions (`DELETE FROM sessions`), rotate API keys / `SUPABASE_SERVICE_ROLE_KEY`, and block abusive IPs at the proxy.
2. **Assess**: Inspect `security_events` and host access logs (without dumping document contents or user secrets) to identify scope and timestamps.
3. **Remediate**: Patch the root cause, verify fixes in staging, and run two-account isolation tests.
4. **Notify**: Follow applicable legal breach-notification obligations for affected users using your legal counsel's guidance.
5. **Post-Incident Review**: Document timeline, impact, and preventative controls.
