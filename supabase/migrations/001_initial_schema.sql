-- NexaDocs Hosted PostgreSQL Schema (Supabase + pgvector)
-- Migration: 001_initial_schema.sql
-- Apply ONLY in a brand-new dedicated Supabase project (dev, staging, or production).
-- If your dashboard already has public.profiles, public.documents, and bucket `nexadocs-files`,
-- DO NOT re-run this file destructively — review and use 003_incremental_local_alignment.sql instead.
-- Note: Run 002_rls_and_storage.sql immediately after this file BEFORE opening registration.

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS vector;

-- 1. User Profiles (1:1 with auth.users managed by Supabase Auth)
CREATE TABLE IF NOT EXISTS public.profiles (
    id UUID PRIMARY KEY REFERENCES auth.users(id) ON DELETE CASCADE,
    full_name TEXT NOT NULL CHECK (char_length(full_name) BETWEEN 2 AND 100),
    email TEXT NOT NULL UNIQUE,
    onboarding_completed BOOLEAN NOT NULL DEFAULT FALSE,
    theme_preference TEXT NOT NULL DEFAULT 'dark' CHECK (theme_preference IN ('dark', 'light')),
    pref_top_k INTEGER NOT NULL DEFAULT 4 CHECK (pref_top_k BETWEEN 1 AND 12),
    pref_min_score DOUBLE PRECISION NOT NULL DEFAULT 0.0 CHECK (pref_min_score BETWEEN 0.0 AND 1.0),
    pref_chunk_size INTEGER NOT NULL DEFAULT 650 CHECK (pref_chunk_size BETWEEN 200 AND 2000),
    pref_chunk_overlap INTEGER NOT NULL DEFAULT 120 CHECK (pref_chunk_overlap >= 0 AND pref_chunk_overlap < pref_chunk_size),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. Documents (Metadata pointing to private Storage bucket `nexadocs-files`, path `<user_id>/<unique_filename>`)
CREATE TABLE IF NOT EXISTS public.documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    file_name TEXT NOT NULL,
    file_type TEXT NOT NULL CHECK (file_type IN ('pdf', 'txt')),
    storage_path TEXT NOT NULL UNIQUE,
    file_size_bytes BIGINT NOT NULL CHECK (file_size_bytes > 0 AND file_size_bytes <= 52428800),
    status TEXT NOT NULL DEFAULT 'uploaded' CHECK (
        status IN (
            'uploaded', 'queued', 'validating', 'uploading',
            'processing', 'extracting', 'embedding', 'indexing',
            'ready', 'failed', 'duplicate'
        )
    ),
    -- Optional extended metadata columns (nullable for compatibility with existing dashboard schema)
    mime_type TEXT,
    sha256_hash TEXT,
    num_pages INTEGER NOT NULL DEFAULT 0 CHECK (num_pages >= 0),
    num_chunks INTEGER NOT NULL DEFAULT 0 CHECK (num_chunks >= 0),
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_documents_user_created ON public.documents(user_id, created_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS idx_documents_user_sha256
    ON public.documents(user_id, sha256_hash)
    WHERE sha256_hash IS NOT NULL;

-- 3. Document Processing Jobs
CREATE TABLE IF NOT EXISTS public.document_processing_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    document_id UUID NOT NULL REFERENCES public.documents(id) ON DELETE CASCADE,
    stage TEXT NOT NULL DEFAULT 'queued',
    progress DOUBLE PRECISION NOT NULL DEFAULT 0.0 CHECK (progress BETWEEN 0.0 AND 1.0),
    attempts INTEGER NOT NULL DEFAULT 0,
    error_summary TEXT,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_jobs_user_status ON public.document_processing_jobs(user_id, stage);

-- 4. Document Chunks
CREATE TABLE IF NOT EXISTS public.document_chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    document_id UUID NOT NULL REFERENCES public.documents(id) ON DELETE CASCADE,
    chunk_code TEXT NOT NULL,
    chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
    page_number INTEGER,
    source_location TEXT,
    content TEXT NOT NULL,
    token_estimate INTEGER,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (document_id, chunk_index)
);
CREATE INDEX IF NOT EXISTS idx_chunks_user_doc ON public.document_chunks(user_id, document_id);

-- 5. Chunk Embeddings (pgvector; 384-dim matches sentence-transformers/all-MiniLM-L6-v2)
CREATE TABLE IF NOT EXISTS public.document_embeddings (
    chunk_id UUID PRIMARY KEY REFERENCES public.document_chunks(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    document_id UUID NOT NULL REFERENCES public.documents(id) ON DELETE CASCADE,
    model_name TEXT NOT NULL DEFAULT 'all-MiniLM-L6-v2',
    embedding vector(384) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_embeddings_user ON public.document_embeddings(user_id);
CREATE INDEX IF NOT EXISTS idx_embeddings_hnsw ON public.document_embeddings USING hnsw (embedding vector_cosine_ops);

-- 6. Chat Conversations
CREATE TABLE IF NOT EXISTS public.chat_conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT 'New Conversation',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_conv_user_updated ON public.chat_conversations(user_id, updated_at DESC);

-- 7. Chat Messages
CREATE TABLE IF NOT EXISTS public.chat_messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    conversation_id UUID NOT NULL REFERENCES public.chat_conversations(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    sources_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    chunks_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    llm_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_messages_user_conv ON public.chat_messages(user_id, conversation_id, created_at ASC);

-- 8. Evaluation Runs
CREATE TABLE IF NOT EXISTS public.evaluation_runs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    top_k INTEGER NOT NULL CHECK (top_k BETWEEN 1 AND 12),
    model_name TEXT,
    summary_json JSONB NOT NULL,
    results_json JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_eval_user_created ON public.evaluation_runs(user_id, created_at DESC);

-- 9. Support Tickets (user_id nullable for pre-login contact requests)
CREATE TABLE IF NOT EXISTS public.support_tickets (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ticket_ref TEXT NOT NULL UNIQUE,
    user_id UUID REFERENCES public.profiles(id) ON DELETE SET NULL,
    email TEXT NOT NULL CHECK (char_length(email) BETWEEN 5 AND 254),
    subject TEXT NOT NULL CHECK (char_length(subject) BETWEEN 3 AND 160),
    message TEXT NOT NULL CHECK (char_length(message) BETWEEN 10 AND 4000),
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'in_progress', 'resolved', 'closed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_tickets_user ON public.support_tickets(user_id, created_at DESC);

-- 10. Versioned Policy Acceptance Records
CREATE TABLE IF NOT EXISTS public.policy_acceptances (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    policy_type TEXT NOT NULL CHECK (policy_type IN ('privacy_policy', 'terms_of_service')),
    policy_version TEXT NOT NULL,
    accepted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, policy_type, policy_version)
);
CREATE INDEX IF NOT EXISTS idx_policy_user ON public.policy_acceptances(user_id, accepted_at DESC);

-- 11. Minimal Account Deletion & Security Audit Events (ZERO PII, passwords, tokens, or doc text)
CREATE TABLE IF NOT EXISTS public.account_deletion_audit (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_hash TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('requested', 'completed', 'partial_failure', 'failed')),
    details TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Tenant-scoped semantic similarity RPC (enforces auth.uid(), never trusts caller user_id)
CREATE OR REPLACE FUNCTION public.match_document_chunks(
    query_embedding vector(384),
    match_count INTEGER DEFAULT 4,
    min_similarity DOUBLE PRECISION DEFAULT 0.0
)
RETURNS TABLE (
    chunk_id UUID,
    document_id UUID,
    document_name TEXT,
    chunk_code TEXT,
    page_number INTEGER,
    content TEXT,
    similarity DOUBLE PRECISION
)
LANGUAGE sql
STABLE
SECURITY INVOKER
AS $$
    SELECT
        c.id AS chunk_id,
        c.document_id,
        d.file_name AS document_name,
        c.chunk_code,
        c.page_number,
        c.content,
        1 - (e.embedding <=> query_embedding) AS similarity
    FROM public.document_embeddings e
    JOIN public.document_chunks c ON c.id = e.chunk_id
    JOIN public.documents d ON d.id = e.document_id
    WHERE e.user_id = auth.uid()
      AND c.user_id = auth.uid()
      AND d.user_id = auth.uid()
      AND d.status = 'ready'
      AND (1 - (e.embedding <=> query_embedding)) >= min_similarity
    ORDER BY e.embedding <=> query_embedding
    LIMIT LEAST(GREATEST(match_count, 1), 20);
$$;

REVOKE ALL ON FUNCTION public.match_document_chunks(vector, INTEGER, DOUBLE PRECISION) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.match_document_chunks(vector, INTEGER, DOUBLE PRECISION) TO authenticated;
