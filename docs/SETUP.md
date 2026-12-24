# NexaDocs Detailed Setup Guide

This guide walks step by step through configuring **Supabase**, **Google Gemini (Free Tier)**, **Ollama (optional local fallback)**, and running **NexaDocs** locally or preparing it for free cloud hosting. For a project overview, see [../README.md](../README.md).

---

## 1. Choose Your Running Mode

| Mode | Required Setup | Best For |
| --- | --- | --- |
| **Cloud Mode (Recommended)** | Supabase project + Gemini Free Tier API key | Multi-user persistence, Auth, Storage, `pgvector`, fast answers |
| **Hybrid Local Mode** | Supabase project + local Ollama | Keeping LLM answers 100% offline while storing docs/vectors in Supabase |
| **Full Offline Mode** | Local SQLite + FAISS + Ollama (no API keys) | Testing without internet or external accounts |

---

## 2. Python Environment Setup (Windows PowerShell)

```powershell
cd D:\Projects\document-qa-assistant
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Verify core packages installed cleanly:
```powershell
python -c "import streamlit, supabase, google.genai, faiss, sentence_transformers; print('OK')"
```

---

## 3. Configure Secrets (`.env` vs `.streamlit/secrets.toml`)

NexaDocs checks **`.streamlit/secrets.toml` first**, then environment variables / **`.env`**.

### Option A — Local `.env` file
```powershell
Copy-Item .env.example .env
```
Edit `.env` with your own values (never commit `.env`).

### Option B — Streamlit secrets file
Create `.streamlit/secrets.toml` (already excluded by `.gitignore`):
```toml
SUPABASE_URL = "https://YOUR_PROJECT_REF.supabase.co"
SUPABASE_KEY = "YOUR_SUPABASE_PUBLISHABLE_OR_ANON_KEY"
SUPABASE_STORAGE_BUCKET = "nexadocs-files"
GEMINI_API_KEY = "YOUR_GEMINI_API_KEY"
```

> **Security check:** Never paste a Supabase `service_role` or `sb_secret_` key into `.env` or `.streamlit/secrets.toml` for the Streamlit app.

---

## 4. Supabase Project Setup

1. Create a free project at https://supabase.com and copy:
   - **Project URL** → `SUPABASE_URL`
   - **Publishable / anon key** → `SUPABASE_KEY`
2. Verify `pgvector` is enabled (**Database → Extensions → `vector`**). Supabase installs it in the `extensions` schema.
3. Run SQL migrations in **Supabase SQL Editor** (review each file before running):
   - **Fresh database**: run `001_initial_schema.sql` → `002_rls_and_storage.sql` (skip `003` and `004` only if `001` already covers your tables; review schema alignment carefully).
   - **Existing dashboard database** (with `profiles`, `documents`, and bucket `nexadocs-files` already created):
     1. Run `supabase/migrations/003_incremental_local_alignment.sql`
     2. Run `supabase/migrations/004_pgvector_cloud_rag.sql`
4. Verify your private Storage bucket exists:
   - Bucket name: **`nexadocs-files`**
   - Public access: **OFF (Private)**
5. Configure **Authentication → URL Configuration**:
   - Site URL: `http://localhost:8501` (update to your deployed URL later)
   - Redirect URLs: add `http://localhost:8501`
6. Configure **Authentication → Email Templates → Reset Password**:
   Use this link format for safe server-side recovery in Streamlit (no tokens in URL fragments):
   ```text
   {{ .SiteURL }}/?token_hash={{ .TokenHash }}&type=recovery
   ```

---

## 5. Google Gemini API Setup (Free Tier Only)

1. Sign in to Google AI Studio: https://aistudio.google.com/apikey
2. Create a free-tier API key and set `GEMINI_API_KEY`.
3. Optionally choose an approved free-tier Flash model in `.env`:
   - `GEMINI_MODEL=gemini-3.5-flash-lite` *(default)*
   - `GEMINI_MODEL=gemini-3.1-flash-lite`
   - `GEMINI_MODEL=gemini-3.6-flash`
   - `GEMINI_MODEL=gemini-3.8-flash`
4. Test key & model availability without generating tokens or spending quota:
   ```powershell
   python -c "from src.llm.gemini_client import GeminiClient; s = GeminiClient().check_status(); print(s.running, s.model_available, s.selected_model); print(s.message)"
   ```

---

## 6. Optional Local Ollama Fallback

1. Install Ollama from https://ollama.com/download
2. Pull the default model:
   ```powershell
   ollama pull llama3.2:3b
   ```
3. Ensure the server is running:
   ```powershell
   ollama serve
   ```
4. Force Ollama mode anytime:
   ```powershell
   $env:LLM_BACKEND="ollama"
   streamlit run app.py
   ```

---

## 7. Launching in Specific Modes (PowerShell)

```powershell
# Default auto mode (uses Supabase + pgvector + Gemini if configured)
streamlit run app.py

# Keep Supabase Auth/Storage, force local FAISS vectors
$env:VECTOR_BACKEND="faiss"; streamlit run app.py

# Force full offline mode (SQLite + FAISS + Ollama)
$env:AUTH_BACKEND="sqlite"; $env:VECTOR_BACKEND="faiss"; $env:LLM_BACKEND="ollama"; streamlit run app.py
```

---

## 8. Before Pushing to GitHub

1. Initialize Git (if not already initialized):
   ```powershell
   git init
   git status
   ```
2. Double-check **none** of these appear in `git status`:
   - `.env` or `.env.*` (only `.env.example` should appear)
   - `.streamlit/secrets.toml`
   - `*.db`, `*.faiss`, `debug.log`, `data/users/`
3. Run tests:
   ```powershell
   pytest -v
   ```
4. Check Streamlit Cloud deployment secrets before going live:
   - Never rely on `http://localhost:11434` on a cloud host.
   - Set `APP_BASE_URL` to your public HTTPS URL so password reset emails redirect correctly.
   - Add your public HTTPS URL to Supabase Auth Redirect URLs.
   - Update operator/support placeholders (`OPERATOR_NAME`, `SUPPORT_EMAIL`, `LEGAL_JURISDICTION`).
