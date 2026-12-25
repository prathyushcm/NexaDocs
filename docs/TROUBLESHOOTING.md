# Troubleshooting

| Symptom | Cause | Fix |
| --- | --- | --- |
| Vercel Project B build exceeds `500 MB` or tries to install PyTorch | Legacy `requirements.txt` with `sentence-transformers` left in `services/embedding_service/` | Keep only `pyproject.toml` (ONNX-only deps) as the primary dependency file; PyTorch fallback deps live in `requirements-pytorch.txt`. |
| `POST /embed` returns `503` on Project B | `EMBEDDING_SERVICE_SECRET` missing on Vercel, invalid `EMBEDDING_BACKEND`, or `/tmp` download failed | Set `EMBEDDING_SERVICE_SECRET` and `EMBEDDING_BACKEND=onnxruntime` in Project B Vercel env vars and inspect Vercel Function logs. |
| `POST /embed` returns `401` from Project A | `EMBEDDING_SERVICE_SECRET` mismatch between Project A and Project B | Rotate/set the exact same secret value in both Vercel projects and redeploy. |
| First cold `/embed` call is slow or times out | Cold Vercel container downloads & SHA-256-verifies `86.7 MB` into `/tmp/nexadocs_onnx` once | Retry once; warm invocations reuse the module-level model singleton. `maxDuration` is `60` s. |
| `GEMINI_API_KEY is not configured` or model rejected | Placeholder key or model outside free-tier allowlist | Add a real Google AI Studio key server-side in Project A (`GEMINI_API_KEY`) and set `GEMINI_MODEL` to one of: `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3.6-flash`, `gemini-3.8-flash`. |
| Email confirmation / password reset redirects to wrong host | Missing Vercel URL in Supabase Auth Redirect URLs | Add `https://rag-nexadocs.vercel.app/auth/callback` (keep `http://localhost:3000/auth/callback` for local dev) and set Site URL in Supabase Dashboard. |
| `Refusing to initialize Supabase client with a service_role/secret key` | Privileged key pasted into `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` | Replace with the public publishable/anon key immediately and rotate the leaked privileged key. |
| Local embedding service fails with `WinError 10048` on port `8000` | Another local process already occupies port `8000` | Run on port `8001` (`EMBEDDING_SERVICE_URL=http://127.0.0.1:8001`). |
| Support form saves ticket but reports email unavailable | `SUPPORT_EMAIL` or `SMTP_*` env vars unset/placeholder | Configure all required `SUPPORT_EMAIL` and `SMTP_*` vars server-side (port `465` forces implicit SSL; `587` uses STARTTLS). |
| Windows `pytest -v` crashes in `faiss/swigfaiss.py` (`0xc0000008`) | Known intermittent Windows Python `3.14` multi-module FAISS import collision | Re-run FAISS tests isolated: `py -3.14 -m pytest tests/test_rag_pipeline.py tests/test_retrieval.py -v`. |
| Scanned PDF reports no extractable text | Image-only PDF without embedded text layer | Use a text-based PDF or run OCR before uploading. |
