# Installation & Setup Guide

Follow these step-by-step instructions to install and run **NexaDocs** locally on Windows (PowerShell).
For Supabase, Google Gemini Free Tier, and mode-switching details, see [SETUP.md](SETUP.md).

## 1. Prerequisites

- **Python**: Version 3.11–3.14 (3.12–3.13 recommended for broadest binary wheel compatibility).
- **RAM**: At least 8 GB (16 GB recommended if running local Ollama `llama3.2:3b`).
- **Disk Space**: ~3–5 GB free for Python packages, the `all-MiniLM-L6-v2` embedding model (~90 MB), and optional local Ollama models (~2 GB).
- **Optional accounts**: A free **Supabase** project (cloud Auth, Storage, `pgvector`) and/or a free **Google AI Studio** key (`GEMINI_API_KEY`). Neither is required for full offline local mode.

## 2. Create a Virtual Environment

```powershell
cd D:\Projects\document-qa-assistant
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks script activation, run once:
```powershell
Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser
```

## 3. Install Python Dependencies

```powershell
python -m pip install --upgrade pip
pip install -r requirements.txt
```

This installs:
- **UI & data**: `streamlit`, `altair`, `pandas`, `numpy`, `python-dotenv`, `requests`
- **Document parsing**: `pypdf`, `langchain-text-splitters`
- **Embeddings & vectors**: `sentence-transformers`, `faiss-cpu`, `supabase`
- **Cloud LLM**: `google-genai`
- **Testing**: `pytest`

## 4. Configure Environment Variables

Copy `.env.example` to `.env` (or configure `.streamlit/secrets.toml`):
```powershell
Copy-Item .env.example .env
```
See [SETUP.md](SETUP.md) for Supabase migrations (`001`–`004`), Storage bucket (`nexadocs-files`), and `GEMINI_API_KEY` setup.

## 5. Optional: Install Ollama for Local LLM Fallback

1. Download Ollama for Windows from https://ollama.com/download and install it.
2. Verify Ollama is on your PATH:
   ```powershell
   ollama --version
   ```
3. Pull the recommended local model for CPU machines:
   ```powershell
   ollama pull llama3.2:3b
   ```
4. Start the Ollama server (if not running in the system tray):
   ```powershell
   ollama serve
   ```

## 6. Run the Application

```powershell
streamlit run app.py
```

Open `http://localhost:8501` in your browser.

To force full offline local mode (SQLite + FAISS + Ollama):
```powershell
$env:AUTH_BACKEND="sqlite"
$env:VECTOR_BACKEND="faiss"
$env:LLM_BACKEND="ollama"
streamlit run app.py
```

## 7. Run Automated Tests

```powershell
pytest -v
```

## 8. Common Troubleshooting

| Issue | Solution |
| --- | --- |
| `GEMINI_API_KEY is not configured` | Add `GEMINI_API_KEY` to `.env` or `.streamlit/secrets.toml`, or set `LLM_BACKEND=ollama`. |
| `ollama is not recognized` | Restart your terminal after installing Ollama, or add `%LOCALAPPDATA%\Programs\Ollama` to `PATH`. |
| `Cannot connect to Ollama at http://localhost:11434` | Start Ollama using `ollama serve` or launch the Ollama desktop app. |
| `Model 'llama3.2:3b' was not found` | Run `ollama pull llama3.2:3b` and click **Verify Service Status** on the Dashboard. |
| `faiss-cpu` install fails on newest Python | Create your virtual environment using Python 3.12 or 3.13 (`py -3.13 -m venv .venv`). |
| Scanned PDF returns "No extractable text" | The PDF contains images rather than selectable text. Use a text-based PDF or apply OCR before uploading. |
| Slow LLM responses on CPU | Use `LLM_BACKEND=gemini` (free tier) or keep `llama3.2:3b` selected and lower `TOP_K` to `3`. |
