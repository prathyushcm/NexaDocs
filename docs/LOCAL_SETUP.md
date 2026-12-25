# Local Development Setup (Windows PowerShell)

For the older Streamlit-only walkthrough, see [SETUP.md](SETUP.md) and [installation.md](installation.md).

## 1. Prerequisites
- **Node.js `20+`** and **npm** (tested locally on Node `24`)
- **Python `3.12`–`3.14`** (Vercel runtime targets `3.12`)
- An existing **Supabase** project with `001`–`004` schema/pgvector tables and private bucket `nexadocs-files`
- A free-tier **Google AI Studio** key (`GEMINI_API_KEY`) for live LLM chat and full evaluation

## 2. Clone Repository
```powershell
git clone https://github.com/prathyushcm/NexaDocs.git
cd NexaDocs
```

## 3. Run the Next.js Frontend (`web/`)
```powershell
cd web
npm ci
Copy-Item .env.example .env.local
```

Edit `web/.env.local` with your own values (never commit `.env.local`):
- `NEXT_PUBLIC_SUPABASE_URL`
- `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` *(publishable/anon key only)*
- `NEXT_PUBLIC_SUPABASE_STORAGE_BUCKET=nexadocs-files`
- `NEXT_PUBLIC_APP_URL=http://localhost:3000`
- `GEMINI_API_KEY` *(free-tier Google AI Studio key)*
- `EMBEDDING_SERVICE_URL=http://127.0.0.1:8001` *(or your deployed embedding HTTPS URL)*
- `EMBEDDING_SERVICE_SECRET=<same secret configured on the embedding service>`

Verify Supabase Auth **Redirect URLs** include `http://localhost:3000/auth/callback`, then start the dev server:
```powershell
npm run dev
```
Open `http://localhost:3000`.

## 4. Run the Embedding API Locally (`services/embedding_service/`)

### Option A — Lightweight ONNX Runtime FP32 (matches Vercel)
```powershell
cd D:\Projects\document-qa-assistant\services\embedding_service
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-onnx.txt
$env:EMBEDDING_BACKEND = "onnxruntime"
py download_onnx_model.py
$env:EMBEDDING_SERVICE_SECRET = "<matching secret from web/.env.local>"
uvicorn main:app --host 127.0.0.1 --port 8001 --workers 1
```

### Option B — Convenience Launcher (reads secret & port from `web/.env.local` without printing)
```powershell
$env:EMBEDDING_BACKEND = "onnxruntime"
py -3.14 services/embedding_service/run_local.py
```
Omit `EMBEDDING_BACKEND` to use the local PyTorch fallback (`sentence_transformers`, requires `requirements-pytorch.txt`).

> **Port conflict note:** Port `8001` is recommended locally if another service already binds port `8000`.

## 5. Optional: Legacy Streamlit Fallback (Root)
```powershell
cd D:\Projects\document-qa-assistant
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
streamlit run app.py
```
For full offline local fallback (SQLite + FAISS + Ollama):
```powershell
$env:AUTH_BACKEND = "sqlite"
$env:VECTOR_BACKEND = "faiss"
$env:LLM_BACKEND = "ollama"
streamlit run app.py
```
