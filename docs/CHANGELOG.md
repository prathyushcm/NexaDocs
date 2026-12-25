# Changelog

Notable milestones on branch `main` (`https://github.com/prathyushcm/NexaDocs`).

## Unreleased — Final Documentation & Repository Cleanup
- Rewrote root [../README.md](../README.md) with accurate production URLs (`https://rag-nexadocs.vercel.app/`, `https://nexa-docs-seven.vercel.app/`), Mermaid architecture diagram, technology stack, deployment guide, limitations, and MIT license section.
- Added structured documentation under `docs/`: `ARCHITECTURE.md`, `FEATURES.md`, `PROJECT_STRUCTURE.md`, `LOCAL_SETUP.md`, `ENVIRONMENT_VARIABLES.md`, `DEPLOYMENT.md`, `EMBEDDING_SERVICE.md`, `DATABASE_AND_SUPABASE.md`, `SECURITY.md`, `TESTING.md`, `TROUBLESHOOTING.md`, `CHANGELOG.md`, and `FINAL_GITHUB_RELEASE_REPORT.md`.
- Archived `LOCALHOST_VERIFICATION_REPORT.md`, `ONNX_BENCHMARK_REPORT.md`, and `VERCEL_DEPLOYMENT_REPORT.md` under `docs/reports/` and updated relative links.
- Removed temporary verification script `test_vercel_embedding.ps1` and superseded root status reports (`FINAL_GIT_READINESS_REPORT.md`, `FINAL_PRODUCTION_DEPLOYMENT_REPORT.md`, `FINAL_VERCEL_DEPLOYMENT_REPORT.md`, `GITHUB_PUSH_REPORT.md`, `ONNX_GITHUB_PUSH_REPORT.md`).

## `213b3d4` — Prepare ONNX embedding service for Vercel deployment (2026-12-25)
- Added `pyproject.toml` (ONNX-only deps + `[tool.vercel] entrypoint = "main:app"`), `.python-version` (`3.12`), `vercel.json` (`maxDuration: 60`, `excludeFiles`), `.vercelignore`, and `requirements-pytorch.txt`.
- Removed ambiguous `services/embedding_service/requirements.txt` (pure `R100` rename to `requirements-pytorch.txt`) so Vercel Python never installs PyTorch.
- Updated `download_onnx_model.py` and `main.py` to auto-select `onnxruntime` and writable `/tmp/nexadocs_onnx` cache when `VERCEL=1`, plus `onnx_cache_warm` in `/health`.

## `106e613` — Add memory-efficient ONNX embedding backend (2026-12-25)
- Added optional `EMBEDDING_BACKEND=onnxruntime` FP32 backend (`all-MiniLM-L6-v2`, `384`-dim L2-normalized, micro-batch `8`, single thread, inference lock, arena disabled by default).
- Added stdlib SHA-256 downloader (`download_onnx_model.py`), `requirements-onnx.txt`, `.dockerignore`, updated `Dockerfile`, and expanded unit/parity tests.
- Updated `.gitignore` to exclude `*.onnx` and `model_cache/`.

## `37c788b` — Prepare NexaDocs for production deployment (2026-12-25)
- Added the complete Next.js 16 App Router application under `web/` (`34` routes + `/_not-found`), FastAPI microservice under `services/embedding_service/`, and restored root `.env.example` with a pointer to `web/.env.example`.
- Implemented authentication, document vault, signed uploads, RAG streaming chat with citations, evaluation dashboard with 4 charts, 5-tab settings, legal/help pages, CSRF origin check, and hidden-recipient SMTP support tickets.

## Earlier Milestones (Legacy Streamlit Application)
- `a593860` — Live demo links and About section updates (later superseded in `37c788b`).
- `5f46d92` — Ignore private `NexaDocs_Backup/` directory.
- `5398936` — Hide support receiving email address from user-facing UI.
- `b548f5f` — Fix support ticket database insertion and PostgreSQL error classification.
- `8b9b6f3` — Improve support email delivery and UI experience.
