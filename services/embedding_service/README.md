# NexaDocs 384-dim Embedding Service (FastAPI)

Lightweight Python microservice serving **exact `all-MiniLM-L6-v2` (384-dim, L2-normalized)** vectors compatible with NexaDocs' existing Supabase `pgvector` schema (`document_embeddings` and `public.match_document_chunks`).

## Measured Local Memory Footprint
Measured live on Python 3.14 (Windows, CPU-only inference with `all-MiniLM-L6-v2` loaded):
- **Private committed memory:** **~1,320 MB (1.32 GB)**
- **Verdict:** **512 MB RAM free tiers (Render Free / Koyeb Free) are likely to OOM** when running PyTorch `sentence-transformers`. Use a host with >= 2 GB RAM (e.g., Hugging Face Spaces CPU Basic at 16 GB RAM if eligible on your account).

## Security
- Every `POST /embed` request requires `Authorization: Bearer <EMBEDDING_SERVICE_SECRET>` (constant-time `hmac.compare_digest`).
- Never expose `EMBEDDING_SERVICE_SECRET` in browser/frontend code (`NEXT_PUBLIC_*`).
- `docs_url` and `redoc_url` are disabled; request text is never logged.

## Local Run (Reads Secret & Port From `web/.env.local` Without Printing)

```powershell
py -3.14 services/embedding_service/run_local.py
```

Default local port is `8001` (matching `EMBEDDING_SERVICE_URL=http://127.0.0.1:8001` in `web/.env.local`).

## Free Hosting Comparison (Verified Current Constraints — 2026)

| Provider | Free Resources | Sleep / Cold Start | Credit Card / Plan Note | Verdict for PyTorch `all-MiniLM-L6-v2` (~1.32 GB) |
| --- | --- | --- | --- | --- |
| **Hugging Face Spaces (CPU Basic)** | 2 vCPU, **16 GB RAM**, 50 GB ephemeral disk | Sleeps on inactivity (~30–60s cold start) | `$0/hr`, but active Docker/Gradio Space creation may require account standing or PRO (`$9/mo`) | **Only zero-cost tier with enough RAM** if available on your HF account |
| **Render (Free Web Service)** | Shared CPU, **512 MB RAM** | Sleeps after 15 min (~30–60s cold start) | No credit card required | **Risk of OOM** (PyTorch committed ~1.32 GB) |
| **Koyeb (Free Web Service)** | 0.1 vCPU, **512 MB RAM** | Sleeps after 1 hr | Card/plan restrictions apply | **Risk of OOM** & eligibility limits |
| **Hugging Face Inference Router API** | Serverless HTTP | Minimal | Free tier gives **`$0.00`** monthly credits (`HTTP 402` without credits) | **Requires paid credits/PRO** |

## Hugging Face Spaces Docker Deployment Steps (When Approved)
1. Create a new **private or public Docker Space** using **CPU Basic (2 vCPU, 16 GB RAM)** if eligible free on your account.
2. Upload `Dockerfile`, `main.py`, `requirements.txt`, and a `README.md` starting with:
   ```yaml
   ---
   title: NexaDocs Embedding Service
   sdk: docker
   app_port: 7860
   ---
   ```
3. In Space **Settings → Variables and secrets**, add Secret `EMBEDDING_SERVICE_SECRET` (a strong random 32-byte value).
4. Once `Running`, set production `EMBEDDING_SERVICE_URL=https://<your-space-url>` and the exact matching `EMBEDDING_SERVICE_SECRET` inside **Vercel → Project Settings → Environment Variables**.
5. Verify `GET /health` (`200`, `auth_configured: true`) and an authenticated `POST /embed` before launching Vercel.
