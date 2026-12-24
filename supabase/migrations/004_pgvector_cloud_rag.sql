-- NexaDocs Incremental Cloud RAG Migration (pgvector 0.8.2 in `extensions` schema)
-- Migration: 004_pgvector_cloud_rag.sql
--
-- IMPORTANT:
-- - DO NOT execute automatically from application code. Review in Supabase SQL Editor first.
-- - Additive & non-destructive: safe to apply to the existing live database with existing
--   `profiles`, `documents`, `policy_acceptances`, `support_tickets`, `chat_conversations`,
--   `chat_messages`, `evaluation_runs`, and private Storage bucket `nexadocs-files`.
-- - Uses the existing `pgvector` extension (v0.8.2) already installed in the `extensions` schema.
--   Does NOT create, move, drop, or reinstall `vector`.
-- - Does NOT modify the existing `public.documents.status` CHECK constraint
--   ('uploaded', 'processing', 'ready', 'failed').
-- - Does NOT modify existing `profiles`, `documents`, or Storage RLS policies.
-- - Does NOT drop tables, delete rows, or touch Storage objects.
-- - Safe to re-run (uses IF NOT EXISTS and pg_catalog / pg_constraint / pg_policies guards).
-- - Vector parity: `all-MiniLM-L6-v2` (384 dimensions), cosine similarity via
--   `1.0 - (e.embedding <=> query_embedding)` matching FAISS IndexFlatIP on L2-normalized vectors.

-- ---------------------------------------------------------------------------
-- 1. Pre-flight check: confirm pgvector is present in `extensions` schema
-- ---------------------------------------------------------------------------
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_extension e
        JOIN pg_namespace n ON n.oid = e.extnamespace
        WHERE e.extname = 'vector'
          AND n.nspname = 'extensions'
    ) THEN
        RAISE EXCEPTION 'Expected pgvector extension in schema "extensions". Aborting migration without changes.';
    END IF;
END $$;

-- ---------------------------------------------------------------------------
-- 2. Safely extend existing `public.documents` (status CHECK left untouched)
-- ---------------------------------------------------------------------------
ALTER TABLE public.documents
    ADD COLUMN IF NOT EXISTS mime_type TEXT,
    ADD COLUMN IF NOT EXISTS sha256_hash TEXT,
    ADD COLUMN IF NOT EXISTS num_pages INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS num_chunks INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS error_message TEXT;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.documents'::regclass
          AND conname = 'chk_documents_num_pages_nonneg'
    ) THEN
        ALTER TABLE public.documents
            ADD CONSTRAINT chk_documents_num_pages_nonneg CHECK (num_pages >= 0);
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.documents'::regclass
          AND conname = 'chk_documents_num_chunks_nonneg'
    ) THEN
        ALTER TABLE public.documents
            ADD CONSTRAINT chk_documents_num_chunks_nonneg CHECK (num_chunks >= 0);
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.documents'::regclass
          AND conname = 'chk_documents_sha256_format'
    ) THEN
        ALTER TABLE public.documents
            ADD CONSTRAINT chk_documents_sha256_format
            CHECK (sha256_hash IS NULL OR sha256_hash ~ '^[0-9a-fA-F]{64}$');
    END IF;

    -- Add composite UNIQUE (id, user_id) only if no primary/unique key already covers it
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint c
        WHERE c.conrelid = 'public.documents'::regclass
          AND c.contype IN ('p', 'u')
          AND (
              SELECT array_agg(a.attname::text ORDER BY u.ord)
              FROM unnest(c.conkey) WITH ORDINALITY AS u(attnum, ord)
              JOIN pg_attribute a
                ON a.attrelid = c.conrelid
               AND a.attnum = u.attnum
          ) = ARRAY['id', 'user_id']
    ) THEN
        ALTER TABLE public.documents
            ADD CONSTRAINT uq_documents_id_user_id UNIQUE (id, user_id);
    END IF;
END $$;

-- Partial unique index prevents duplicate file hashes per user while allowing NULL on legacy rows
CREATE UNIQUE INDEX IF NOT EXISTS idx_documents_user_sha256
    ON public.documents (user_id, sha256_hash)
    WHERE sha256_hash IS NOT NULL;

-- ---------------------------------------------------------------------------
-- 3. Create `public.document_processing_jobs`
--    Fine-grained ingestion stages live here without altering documents.status CHECK.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.document_processing_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL,
    user_id UUID NOT NULL,
    stage TEXT NOT NULL DEFAULT 'queued' CHECK (
        stage IN (
            'queued', 'validating', 'uploading', 'extracting',
            'chunking', 'embedding', 'indexing', 'ready', 'failed', 'duplicate'
        )
    ),
    progress DOUBLE PRECISION NOT NULL DEFAULT 0.0 CHECK (progress >= 0.0 AND progress <= 1.0),
    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    error_summary TEXT,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_jobs_document_user
        FOREIGN KEY (document_id, user_id)
        REFERENCES public.documents (id, user_id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_jobs_user_stage
    ON public.document_processing_jobs (user_id, stage);
CREATE INDEX IF NOT EXISTS idx_jobs_user_doc_created
    ON public.document_processing_jobs (user_id, document_id, created_at DESC);

-- ---------------------------------------------------------------------------
-- 4. Create `public.document_chunks`
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.document_chunks (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id UUID NOT NULL,
    user_id UUID NOT NULL,
    chunk_code TEXT NOT NULL CHECK (char_length(chunk_code) > 0),
    chunk_index INTEGER NOT NULL CHECK (chunk_index >= 0),
    page_number INTEGER CHECK (page_number IS NULL OR page_number >= 1),
    source_location TEXT,
    content TEXT NOT NULL CHECK (char_length(content) > 0),
    token_estimate INTEGER CHECK (token_estimate IS NULL OR token_estimate >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_chunks_doc_index UNIQUE (document_id, chunk_index),
    CONSTRAINT uq_chunks_id_doc_user UNIQUE (id, document_id, user_id),
    CONSTRAINT fk_chunks_document_user
        FOREIGN KEY (document_id, user_id)
        REFERENCES public.documents (id, user_id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_chunks_user_doc
    ON public.document_chunks (user_id, document_id);

-- ---------------------------------------------------------------------------
-- 5. Create `public.document_embeddings` (384-dim pgvector in `extensions`)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.document_embeddings (
    chunk_id UUID PRIMARY KEY,
    document_id UUID NOT NULL,
    user_id UUID NOT NULL,
    model_name TEXT NOT NULL DEFAULT 'all-MiniLM-L6-v2' CHECK (char_length(model_name) > 0),
    embedding_dim INTEGER NOT NULL DEFAULT 384 CHECK (embedding_dim = 384),
    embedding extensions.vector(384) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_embeddings_chunk_doc_user
        FOREIGN KEY (chunk_id, document_id, user_id)
        REFERENCES public.document_chunks (id, document_id, user_id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_embeddings_user_doc
    ON public.document_embeddings (user_id, document_id);
CREATE INDEX IF NOT EXISTS idx_embeddings_user_model
    ON public.document_embeddings (user_id, model_name);
CREATE INDEX IF NOT EXISTS idx_embeddings_hnsw_cosine
    ON public.document_embeddings
    USING hnsw (embedding extensions.vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

-- ---------------------------------------------------------------------------
-- 6. Strict Table Grants & FORCE Row Level Security on New Tables Only
--    (Zero anonymous access; authenticated users access strictly auth.uid() = user_id)
-- ---------------------------------------------------------------------------
REVOKE ALL ON TABLE public.document_processing_jobs FROM PUBLIC, anon;
REVOKE ALL ON TABLE public.document_chunks FROM PUBLIC, anon;
REVOKE ALL ON TABLE public.document_embeddings FROM PUBLIC, anon;

GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.document_processing_jobs TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.document_chunks TO authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.document_embeddings TO authenticated;

ALTER TABLE public.document_processing_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_processing_jobs FORCE ROW LEVEL SECURITY;

ALTER TABLE public.document_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_chunks FORCE ROW LEVEL SECURITY;

ALTER TABLE public.document_embeddings ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_embeddings FORCE ROW LEVEL SECURITY;

DO $$
BEGIN
    -- document_processing_jobs
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'document_processing_jobs' AND policyname = 'jobs_select_own') THEN
        CREATE POLICY jobs_select_own ON public.document_processing_jobs FOR SELECT TO authenticated USING (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'document_processing_jobs' AND policyname = 'jobs_insert_own') THEN
        CREATE POLICY jobs_insert_own ON public.document_processing_jobs FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'document_processing_jobs' AND policyname = 'jobs_update_own') THEN
        CREATE POLICY jobs_update_own ON public.document_processing_jobs FOR UPDATE TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'document_processing_jobs' AND policyname = 'jobs_delete_own') THEN
        CREATE POLICY jobs_delete_own ON public.document_processing_jobs FOR DELETE TO authenticated USING (auth.uid() = user_id);
    END IF;

    -- document_chunks
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'document_chunks' AND policyname = 'chunks_select_own') THEN
        CREATE POLICY chunks_select_own ON public.document_chunks FOR SELECT TO authenticated USING (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'document_chunks' AND policyname = 'chunks_insert_own') THEN
        CREATE POLICY chunks_insert_own ON public.document_chunks FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'document_chunks' AND policyname = 'chunks_update_own') THEN
        CREATE POLICY chunks_update_own ON public.document_chunks FOR UPDATE TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'document_chunks' AND policyname = 'chunks_delete_own') THEN
        CREATE POLICY chunks_delete_own ON public.document_chunks FOR DELETE TO authenticated USING (auth.uid() = user_id);
    END IF;

    -- document_embeddings
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'document_embeddings' AND policyname = 'embeddings_select_own') THEN
        CREATE POLICY embeddings_select_own ON public.document_embeddings FOR SELECT TO authenticated USING (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'document_embeddings' AND policyname = 'embeddings_insert_own') THEN
        CREATE POLICY embeddings_insert_own ON public.document_embeddings FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'document_embeddings' AND policyname = 'embeddings_update_own') THEN
        CREATE POLICY embeddings_update_own ON public.document_embeddings FOR UPDATE TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'document_embeddings' AND policyname = 'embeddings_delete_own') THEN
        CREATE POLICY embeddings_delete_own ON public.document_embeddings FOR DELETE TO authenticated USING (auth.uid() = user_id);
    END IF;
END $$;

-- ---------------------------------------------------------------------------
-- 7. Tenant-Scoped Semantic Retrieval RPC (`public.match_document_chunks`)
--    - SECURITY INVOKER so PostgreSQL RLS is enforced on every referenced table.
--    - SET search_path = public, extensions for deterministic operator resolution.
--    - Uses pgvector 0.8.2 transaction-local iterative scan (`is_local = true`)
--      so multi-tenant HNSW filtering does not under-fetch or leak pool state.
-- ---------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.match_document_chunks(
    query_embedding extensions.vector(384),
    match_count INTEGER DEFAULT 4,
    min_similarity DOUBLE PRECISION DEFAULT 0.0,
    expected_model TEXT DEFAULT 'all-MiniLM-L6-v2',
    filter_document_ids UUID[] DEFAULT NULL
)
RETURNS TABLE (
    chunk_id UUID,
    document_id UUID,
    document_name TEXT,
    file_type TEXT,
    chunk_code TEXT,
    chunk_index INTEGER,
    page_number INTEGER,
    source_location TEXT,
    content TEXT,
    similarity DOUBLE PRECISION
)
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, extensions
AS $$
DECLARE
    v_uid UUID := auth.uid();
    v_limit INTEGER := LEAST(GREATEST(COALESCE(match_count, 4), 1), 20);
    v_min_sim DOUBLE PRECISION := COALESCE(min_similarity, 0.0);
    v_model TEXT := COALESCE(NULLIF(btrim(expected_model), ''), 'all-MiniLM-L6-v2');
BEGIN
    -- Fail closed if no authenticated JWT user context is present
    IF v_uid IS NULL OR query_embedding IS NULL THEN
        RETURN;
    END IF;

    -- pgvector 0.8.2: keep HNSW iterative scan local to this transaction only
    PERFORM set_config('hnsw.iterative_scan', 'relaxed_order', true);

    RETURN QUERY
    WITH candidates AS (
        SELECT
            c.id AS chunk_id,
            c.document_id,
            d.file_name AS document_name,
            d.file_type,
            c.chunk_code,
            c.chunk_index,
            c.page_number,
            c.source_location,
            c.content,
            (e.embedding <=> query_embedding) AS cosine_distance,
            (1.0 - (e.embedding <=> query_embedding))::double precision AS similarity
        FROM public.document_embeddings e
        JOIN public.document_chunks c
          ON c.id = e.chunk_id
         AND c.document_id = e.document_id
         AND c.user_id = e.user_id
        JOIN public.documents d
          ON d.id = e.document_id
         AND d.user_id = e.user_id
        WHERE e.user_id = v_uid
          AND c.user_id = v_uid
          AND d.user_id = v_uid
          AND d.status = 'ready'
          AND e.model_name = v_model
          AND (filter_document_ids IS NULL OR e.document_id = ANY(filter_document_ids))
          AND (1.0 - (e.embedding <=> query_embedding)) >= v_min_sim
        ORDER BY e.embedding <=> query_embedding ASC
        LIMIT v_limit
    )
    SELECT
        candidates.chunk_id,
        candidates.document_id,
        candidates.document_name,
        candidates.file_type,
        candidates.chunk_code,
        candidates.chunk_index,
        candidates.page_number,
        candidates.source_location,
        candidates.content,
        candidates.similarity
    FROM candidates
    ORDER BY candidates.similarity DESC;
END;
$$;

REVOKE ALL ON FUNCTION public.match_document_chunks(
    extensions.vector, INTEGER, DOUBLE PRECISION, TEXT, UUID[]
) FROM PUBLIC, anon;

GRANT EXECUTE ON FUNCTION public.match_document_chunks(
    extensions.vector, INTEGER, DOUBLE PRECISION, TEXT, UUID[]
) TO authenticated;

-- ---------------------------------------------------------------------------
-- 8. Optional read-only post-migration verification queries (run separately)
-- ---------------------------------------------------------------------------
-- SELECT table_name, column_name, data_type, udt_name, is_nullable
-- FROM information_schema.columns
-- WHERE table_schema = 'public'
--   AND table_name IN ('documents', 'document_processing_jobs', 'document_chunks', 'document_embeddings')
-- ORDER BY table_name, ordinal_position;
--
-- SELECT conrelid::regclass AS table_name, conname, contype, pg_get_constraintdef(oid) AS definition
-- FROM pg_constraint
-- WHERE conrelid IN (
--     'public.documents'::regclass,
--     'public.document_processing_jobs'::regclass,
--     'public.document_chunks'::regclass,
--     'public.document_embeddings'::regclass
-- )
-- ORDER BY table_name, contype, conname;
--
-- SELECT tablename, rowsecurity, relforcerowsecurity
-- FROM pg_tables t
-- JOIN pg_class c ON c.relname = t.tablename AND c.relnamespace = 'public'::regnamespace
-- WHERE schemaname = 'public'
--   AND tablename IN ('document_processing_jobs', 'document_chunks', 'document_embeddings');
--
-- SELECT schemaname, tablename, policyname, cmd, roles
-- FROM pg_policies
-- WHERE schemaname = 'public'
--   AND tablename IN ('document_processing_jobs', 'document_chunks', 'document_embeddings')
-- ORDER BY tablename, policyname;
--
-- SELECT proname, prosecdef, proconfig, pg_get_function_identity_arguments(oid) AS args
-- FROM pg_proc
-- WHERE pronamespace = 'public'::regnamespace
--   AND proname = 'match_document_chunks';
