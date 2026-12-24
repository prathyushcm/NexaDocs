-- NexaDocs Safe Incremental Migration for Existing Supabase Dashboard
-- Migration: 003_incremental_local_alignment.sql
--
-- IMPORTANT:
-- - DO NOT execute automatically from application code. Review in Supabase SQL Editor first.
-- - Safe & non-destructive: does NOT drop tables, delete data, or modify your existing
--   `public.documents` table or `nexadocs-files` Storage bucket/policies.
-- - Uses `user_id` consistently to match your existing `public.documents` schema and
--   `src/auth/supabase_auth_service.py`.
-- - Uses `IF NOT EXISTS` guards against `pg_policies` so re-running never creates duplicate policies.

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- 1. Safely add missing optional columns to existing `public.profiles` table
ALTER TABLE public.profiles
    ADD COLUMN IF NOT EXISTS onboarding_completed BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS theme_preference TEXT NOT NULL DEFAULT 'dark',
    ADD COLUMN IF NOT EXISTS pref_top_k INTEGER NOT NULL DEFAULT 4,
    ADD COLUMN IF NOT EXISTS pref_min_score DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    ADD COLUMN IF NOT EXISTS pref_chunk_size INTEGER NOT NULL DEFAULT 650,
    ADD COLUMN IF NOT EXISTS pref_chunk_overlap INTEGER NOT NULL DEFAULT 120,
    ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW();

-- Add CHECK constraints on `public.profiles` only if not already present
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_profiles_theme_pref') THEN
        ALTER TABLE public.profiles
            ADD CONSTRAINT chk_profiles_theme_pref CHECK (theme_preference IN ('dark', 'light'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_profiles_pref_top_k') THEN
        ALTER TABLE public.profiles
            ADD CONSTRAINT chk_profiles_pref_top_k CHECK (pref_top_k BETWEEN 1 AND 12);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_profiles_pref_min_score') THEN
        ALTER TABLE public.profiles
            ADD CONSTRAINT chk_profiles_pref_min_score CHECK (pref_min_score BETWEEN 0.0 AND 1.0);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_profiles_pref_chunk_size') THEN
        ALTER TABLE public.profiles
            ADD CONSTRAINT chk_profiles_pref_chunk_size CHECK (pref_chunk_size BETWEEN 200 AND 2000);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'chk_profiles_pref_chunk_overlap') THEN
        ALTER TABLE public.profiles
            ADD CONSTRAINT chk_profiles_pref_chunk_overlap CHECK (pref_chunk_overlap >= 0 AND pref_chunk_overlap < pref_chunk_size);
    END IF;
END $$;

-- 2. Missing table: policy_acceptances
CREATE TABLE IF NOT EXISTS public.policy_acceptances (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    policy_type TEXT NOT NULL CHECK (policy_type IN ('privacy_policy', 'terms_of_service')),
    policy_version TEXT NOT NULL,
    accepted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, policy_type, policy_version)
);
CREATE INDEX IF NOT EXISTS idx_policy_user ON public.policy_acceptances(user_id, accepted_at DESC);

-- 3. Missing table: support_tickets (user_id nullable for pre-login contact requests)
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

-- 4. Missing table: chat_conversations
CREATE TABLE IF NOT EXISTS public.chat_conversations (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES public.profiles(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT 'New Conversation',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_conv_user_updated ON public.chat_conversations(user_id, updated_at DESC);

-- 5. Missing table: chat_messages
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

-- 6. Missing table: evaluation_runs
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

-- 7. Enable & FORCE RLS on the newly created tables only (existing documents untouched)
ALTER TABLE public.policy_acceptances ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.policy_acceptances FORCE ROW LEVEL SECURITY;

ALTER TABLE public.support_tickets ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.support_tickets FORCE ROW LEVEL SECURITY;

ALTER TABLE public.chat_conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.chat_conversations FORCE ROW LEVEL SECURITY;

ALTER TABLE public.chat_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.chat_messages FORCE ROW LEVEL SECURITY;

ALTER TABLE public.evaluation_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.evaluation_runs FORCE ROW LEVEL SECURITY;

-- 8. Create RLS policies ONLY if they do not already exist (avoids duplicate policies)
DO $$
BEGIN
    -- policy_acceptances
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'policy_acceptances' AND policyname = 'policy_select_own') THEN
        CREATE POLICY policy_select_own ON public.policy_acceptances FOR SELECT TO authenticated USING (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'policy_acceptances' AND policyname = 'policy_insert_own') THEN
        CREATE POLICY policy_insert_own ON public.policy_acceptances FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'policy_acceptances' AND policyname = 'policy_delete_own') THEN
        CREATE POLICY policy_delete_own ON public.policy_acceptances FOR DELETE TO authenticated USING (auth.uid() = user_id);
    END IF;

    -- support_tickets
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'support_tickets' AND policyname = 'tickets_select_own') THEN
        CREATE POLICY tickets_select_own ON public.support_tickets FOR SELECT TO authenticated USING (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'support_tickets' AND policyname = 'tickets_insert_auth') THEN
        CREATE POLICY tickets_insert_auth ON public.support_tickets FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'support_tickets' AND policyname = 'tickets_insert_anon') THEN
        CREATE POLICY tickets_insert_anon ON public.support_tickets FOR INSERT TO anon WITH CHECK (user_id IS NULL);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'support_tickets' AND policyname = 'tickets_delete_own') THEN
        CREATE POLICY tickets_delete_own ON public.support_tickets FOR DELETE TO authenticated USING (auth.uid() = user_id);
    END IF;

    -- chat_conversations
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'chat_conversations' AND policyname = 'conv_select_own') THEN
        CREATE POLICY conv_select_own ON public.chat_conversations FOR SELECT TO authenticated USING (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'chat_conversations' AND policyname = 'conv_insert_own') THEN
        CREATE POLICY conv_insert_own ON public.chat_conversations FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'chat_conversations' AND policyname = 'conv_update_own') THEN
        CREATE POLICY conv_update_own ON public.chat_conversations FOR UPDATE TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'chat_conversations' AND policyname = 'conv_delete_own') THEN
        CREATE POLICY conv_delete_own ON public.chat_conversations FOR DELETE TO authenticated USING (auth.uid() = user_id);
    END IF;

    -- chat_messages
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'chat_messages' AND policyname = 'messages_select_own') THEN
        CREATE POLICY messages_select_own ON public.chat_messages FOR SELECT TO authenticated USING (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'chat_messages' AND policyname = 'messages_insert_own') THEN
        CREATE POLICY messages_insert_own ON public.chat_messages FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'chat_messages' AND policyname = 'messages_update_own') THEN
        CREATE POLICY messages_update_own ON public.chat_messages FOR UPDATE TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'chat_messages' AND policyname = 'messages_delete_own') THEN
        CREATE POLICY messages_delete_own ON public.chat_messages FOR DELETE TO authenticated USING (auth.uid() = user_id);
    END IF;

    -- evaluation_runs
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'evaluation_runs' AND policyname = 'eval_select_own') THEN
        CREATE POLICY eval_select_own ON public.evaluation_runs FOR SELECT TO authenticated USING (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'evaluation_runs' AND policyname = 'eval_insert_own') THEN
        CREATE POLICY eval_insert_own ON public.evaluation_runs FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'evaluation_runs' AND policyname = 'eval_update_own') THEN
        CREATE POLICY eval_update_own ON public.evaluation_runs FOR UPDATE TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_policies WHERE schemaname = 'public' AND tablename = 'evaluation_runs' AND policyname = 'eval_delete_own') THEN
        CREATE POLICY eval_delete_own ON public.evaluation_runs FOR DELETE TO authenticated USING (auth.uid() = user_id);
    END IF;
END $$;

-- 9. Optional read-only verification queries (uncomment and run separately to inspect):
-- SELECT table_name, column_name, data_type, is_nullable
-- FROM information_schema.columns
-- WHERE table_schema = 'public'
--   AND table_name IN ('profiles', 'documents', 'policy_acceptances', 'support_tickets', 'chat_conversations', 'chat_messages', 'evaluation_runs')
-- ORDER BY table_name, ordinal_position;
--
-- SELECT schemaname, tablename, policyname, cmd, roles
-- FROM pg_policies
-- WHERE schemaname IN ('public', 'storage')
-- ORDER BY schemaname, tablename, policyname;
--
-- SELECT id, name, public, file_size_limit, allowed_mime_types
-- FROM storage.buckets
-- WHERE id = 'nexadocs-files';
