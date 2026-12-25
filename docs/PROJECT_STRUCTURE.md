# Project Structure

```text
document-qa-assistant/
├── .env.example                            # Root legacy Streamlit env template (placeholders only)
├── .gitignore                              # Excludes secrets, backups, DBs, *.onnx, model_cache/, data/
├── LICENSE                                 # MIT License (Copyright 2026 NexaDocs Contributors)
├── README.md                               # Official project documentation
├── app.py                                  # Legacy Streamlit fallback application
├── requirements.txt                        # Legacy Streamlit Python dependencies
├── supabase_client.py                      # Legacy Streamlit Supabase helper
├── test_supabase.py                        # Legacy Supabase connection smoke check
│
├── web/                                    # Vercel Project A — Next.js 16 (App Router)
│   ├── .env.example                        # Placeholder env template for Next.js + Vercel
│   ├── .gitignore                          # Excludes node_modules/, .next/, .env*, *.tsbuildinfo
│   ├── AGENTS.md                           # Auto-managed Next.js agent note
│   ├── README.md                           # Brief web/ dev note pointing to root README
│   ├── eslint.config.mjs                   # ESLint 10 config
│   ├── next.config.ts                      # Security headers, cacheComponents: false
│   ├── package.json                        # Next.js 16.5.3, React 19.3.1, Node >= 20
│   ├── package-lock.json                   # Locked npm dependency tree
│   ├── tsconfig.json                       # Strict TypeScript 5 config
│   ├── vercel.json                         # framework: nextjs, npm ci, npm run build
│   ├── public/                             # Static SVG assets
│   ├── src/
│   │   ├── proxy.ts                        # Next.js proxy middleware (SSR cookies + redirects)
│   │   ├── types/domain.ts                 # Shared domain types
│   │   ├── app/
│   │   │   ├── page.tsx, layout.tsx, globals.css, favicon.ico
│   │   │   ├── about/, contact/, data-deletion/, faq/, help/, privacy/, terms/
│   │   │   ├── (auth)/                     # login, signup, forgot-password, reset-password
│   │   │   ├── (workspace)/                # layout, dashboard, documents, chat, knowledge-base, evaluation, settings
│   │   │   ├── auth/                       # callback/route.ts, signout/route.ts
│   │   │   └── api/                        # 14 route handlers:
│   │   │                                   #   chat, chat/conversations, chat/conversations/[id]
│   │   │                                   #   documents, documents/[id], [id]/download, [id]/process
│   │   │                                   #   documents/samples, documents/upload-url
│   │   │                                   #   evaluate, health, policies/accept, profile, support
│   │   ├── components/                     # 18 UI & workspace components
│   │   │   # AuthForms, AuthShell, BrandMark, ChatView, DocumentsView, EmptyState,
│   │   │   # EvaluationCharts, EvaluationView, Icons, InfoShell, KnowledgeBaseView,
│   │   │   # PageHeader, SettingsView, Skeleton, StatusBadge, SupportForm,
│   │   │   # ThemeToggle, WorkspaceShell
│   │   └── lib/                            # 20 server/shared helper modules:
│   │       # auth/(server, validation), db/errors, email/support-email,
│   │       # embeddings/(provider, service-client), evaluation/(dataset, evaluator),
│   │       # ingestion/(document-loader, text-cleaner, text-splitter),
│   │       # llm/(gemini, prompt-templates), security/(origin, rate-limit),
│   │       # storage/documents, supabase/(client, env, server, session)
│   └── tests/
│       ├── nexadocs.test.ts                # Core unit tests
│       ├── integration.test.ts             # Mocked integration tests (embedding, SMTP, PDF)
│       ├── phase2.test.ts                  # Evaluation metrics, placeholders, history framing
│       └── e2e/verify_app.py               # Playwright verification script
│
├── services/
│   └── embedding_service/                  # Vercel Project B — FastAPI + ONNX FP32
│       ├── .dockerignore                   # Docker build exclusions (optional local container)
│       ├── .python-version                 # Pins Python 3.12 on Vercel
│       ├── .vercelignore                   # Excludes tests, Docker files, README, caches
│       ├── Dockerfile                      # Optional local/container build (ONNX default)
│       ├── README.md                       # Service-specific run & config notes
│       ├── download_onnx_model.py          # Stdlib HTTPS + SHA-256 downloader (/tmp on Vercel)
│       ├── main.py                         # FastAPI app (`main:app`: GET /health, POST /embed)
│       ├── pyproject.toml                  # Canonical ONNX-only deps + [tool.vercel] entrypoint
│       ├── requirements-onnx.txt           # Standalone pip ONNX-only deps
│       ├── requirements-pytorch.txt        # Optional local PyTorch fallback deps
│       ├── run_local.py                    # Local helper reading secret/port from web/.env.local
│       ├── test_service.py                 # 10 unit, validation, SHA-256, & parity tests
│       └── vercel.json                     # maxDuration: 60 & excludeFiles
│
├── src/                                    # Legacy Streamlit Python modules (auth, rag, llm, ui, etc.)
├── supabase/
│   └── migrations/
│       ├── 001_initial_schema.sql
│       ├── 002_rls_and_storage.sql
│       ├── 003_incremental_local_alignment.sql
│       └── 004_pgvector_cloud_rag.sql
├── sample_data/                            # 6 starter AI/ML TXT documents + README.md
├── tests/                                  # Legacy Python pytest regression suite
└── docs/
    ├── ARCHITECTURE.md, FEATURES.md, PROJECT_STRUCTURE.md, LOCAL_SETUP.md
    ├── ENVIRONMENT_VARIABLES.md, DEPLOYMENT.md, EMBEDDING_SERVICE.md
    ├── DATABASE_AND_SUPABASE.md, SECURITY.md, TESTING.md, TROUBLESHOOTING.md
    ├── CHANGELOG.md, FINAL_GITHUB_RELEASE_REPORT.md
    ├── reports/                            # Preserved milestone & benchmark snapshots
    │   ├── LOCALHOST_VERIFICATION_REPORT.md
    │   ├── ONNX_BENCHMARK_REPORT.md
    │   └── VERCEL_DEPLOYMENT_REPORT.md
    └── (preserved legacy/Streamlit guides: SETUP.md, installation.md,
         PRODUCTION_SETUP.md, SECURITY_AND_ARCHITECTURE.md,
         LEGACY_STREAMLIT_ARCHITECTURE.md, workflow.md, evaluation_report.md, project_report.md)
```
