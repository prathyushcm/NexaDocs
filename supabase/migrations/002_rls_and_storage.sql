-- NexaDocs Row Level Security (RLS) & Private Storage Bucket Policies
-- Migration: 002_rls_and_storage.sql
-- Security invariant: Ownership is ALWAYS verified against auth.uid(), never a client-supplied user ID.
-- Idempotent: Drops matching policy names before re-creating so re-runs never create duplicates.
-- Note: On an existing dashboard with live data, prefer 003_incremental_local_alignment.sql.

-- Enable & FORCE RLS on every table
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.profiles FORCE ROW LEVEL SECURITY;
ALTER TABLE public.documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.documents FORCE ROW LEVEL SECURITY;
ALTER TABLE public.document_processing_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_processing_jobs FORCE ROW LEVEL SECURITY;
ALTER TABLE public.document_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_chunks FORCE ROW LEVEL SECURITY;
ALTER TABLE public.document_embeddings ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_embeddings FORCE ROW LEVEL SECURITY;
ALTER TABLE public.chat_conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.chat_conversations FORCE ROW LEVEL SECURITY;
ALTER TABLE public.chat_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.chat_messages FORCE ROW LEVEL SECURITY;
ALTER TABLE public.evaluation_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.evaluation_runs FORCE ROW LEVEL SECURITY;
ALTER TABLE public.support_tickets ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.support_tickets FORCE ROW LEVEL SECURITY;
ALTER TABLE public.policy_acceptances ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.policy_acceptances FORCE ROW LEVEL SECURITY;
ALTER TABLE public.account_deletion_audit ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.account_deletion_audit FORCE ROW LEVEL SECURITY;

-- 1. profiles (user owns their own row only)
DROP POLICY IF EXISTS profiles_select_own ON public.profiles;
DROP POLICY IF EXISTS profiles_insert_own ON public.profiles;
DROP POLICY IF EXISTS profiles_update_own ON public.profiles;
DROP POLICY IF EXISTS profiles_delete_own ON public.profiles;
CREATE POLICY profiles_select_own ON public.profiles FOR SELECT TO authenticated USING (auth.uid() = id);
CREATE POLICY profiles_insert_own ON public.profiles FOR INSERT TO authenticated WITH CHECK (auth.uid() = id);
CREATE POLICY profiles_update_own ON public.profiles FOR UPDATE TO authenticated USING (auth.uid() = id) WITH CHECK (auth.uid() = id);
CREATE POLICY profiles_delete_own ON public.profiles FOR DELETE TO authenticated USING (auth.uid() = id);

-- 2. documents
DROP POLICY IF EXISTS documents_select_own ON public.documents;
DROP POLICY IF EXISTS documents_insert_own ON public.documents;
DROP POLICY IF EXISTS documents_update_own ON public.documents;
DROP POLICY IF EXISTS documents_delete_own ON public.documents;
CREATE POLICY documents_select_own ON public.documents FOR SELECT TO authenticated USING (auth.uid() = user_id);
CREATE POLICY documents_insert_own ON public.documents FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);
CREATE POLICY documents_update_own ON public.documents FOR UPDATE TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
CREATE POLICY documents_delete_own ON public.documents FOR DELETE TO authenticated USING (auth.uid() = user_id);

-- 3. document_processing_jobs
DROP POLICY IF EXISTS jobs_select_own ON public.document_processing_jobs;
DROP POLICY IF EXISTS jobs_insert_own ON public.document_processing_jobs;
DROP POLICY IF EXISTS jobs_update_own ON public.document_processing_jobs;
DROP POLICY IF EXISTS jobs_delete_own ON public.document_processing_jobs;
CREATE POLICY jobs_select_own ON public.document_processing_jobs FOR SELECT TO authenticated USING (auth.uid() = user_id);
CREATE POLICY jobs_insert_own ON public.document_processing_jobs FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);
CREATE POLICY jobs_update_own ON public.document_processing_jobs FOR UPDATE TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
CREATE POLICY jobs_delete_own ON public.document_processing_jobs FOR DELETE TO authenticated USING (auth.uid() = user_id);

-- 4. document_chunks
DROP POLICY IF EXISTS chunks_select_own ON public.document_chunks;
DROP POLICY IF EXISTS chunks_insert_own ON public.document_chunks;
DROP POLICY IF EXISTS chunks_update_own ON public.document_chunks;
DROP POLICY IF EXISTS chunks_delete_own ON public.document_chunks;
CREATE POLICY chunks_select_own ON public.document_chunks FOR SELECT TO authenticated USING (auth.uid() = user_id);
CREATE POLICY chunks_insert_own ON public.document_chunks FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);
CREATE POLICY chunks_update_own ON public.document_chunks FOR UPDATE TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
CREATE POLICY chunks_delete_own ON public.document_chunks FOR DELETE TO authenticated USING (auth.uid() = user_id);

-- 5. document_embeddings
DROP POLICY IF EXISTS embeddings_select_own ON public.document_embeddings;
DROP POLICY IF EXISTS embeddings_insert_own ON public.document_embeddings;
DROP POLICY IF EXISTS embeddings_update_own ON public.document_embeddings;
DROP POLICY IF EXISTS embeddings_delete_own ON public.document_embeddings;
CREATE POLICY embeddings_select_own ON public.document_embeddings FOR SELECT TO authenticated USING (auth.uid() = user_id);
CREATE POLICY embeddings_insert_own ON public.document_embeddings FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);
CREATE POLICY embeddings_update_own ON public.document_embeddings FOR UPDATE TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
CREATE POLICY embeddings_delete_own ON public.document_embeddings FOR DELETE TO authenticated USING (auth.uid() = user_id);

-- 6. chat_conversations
DROP POLICY IF EXISTS conv_select_own ON public.chat_conversations;
DROP POLICY IF EXISTS conv_insert_own ON public.chat_conversations;
DROP POLICY IF EXISTS conv_update_own ON public.chat_conversations;
DROP POLICY IF EXISTS conv_delete_own ON public.chat_conversations;
CREATE POLICY conv_select_own ON public.chat_conversations FOR SELECT TO authenticated USING (auth.uid() = user_id);
CREATE POLICY conv_insert_own ON public.chat_conversations FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);
CREATE POLICY conv_update_own ON public.chat_conversations FOR UPDATE TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
CREATE POLICY conv_delete_own ON public.chat_conversations FOR DELETE TO authenticated USING (auth.uid() = user_id);

-- 7. chat_messages
DROP POLICY IF EXISTS messages_select_own ON public.chat_messages;
DROP POLICY IF EXISTS messages_insert_own ON public.chat_messages;
DROP POLICY IF EXISTS messages_update_own ON public.chat_messages;
DROP POLICY IF EXISTS messages_delete_own ON public.chat_messages;
CREATE POLICY messages_select_own ON public.chat_messages FOR SELECT TO authenticated USING (auth.uid() = user_id);
CREATE POLICY messages_insert_own ON public.chat_messages FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);
CREATE POLICY messages_update_own ON public.chat_messages FOR UPDATE TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
CREATE POLICY messages_delete_own ON public.chat_messages FOR DELETE TO authenticated USING (auth.uid() = user_id);

-- 8. evaluation_runs
DROP POLICY IF EXISTS eval_select_own ON public.evaluation_runs;
DROP POLICY IF EXISTS eval_insert_own ON public.evaluation_runs;
DROP POLICY IF EXISTS eval_update_own ON public.evaluation_runs;
DROP POLICY IF EXISTS eval_delete_own ON public.evaluation_runs;
CREATE POLICY eval_select_own ON public.evaluation_runs FOR SELECT TO authenticated USING (auth.uid() = user_id);
CREATE POLICY eval_insert_own ON public.evaluation_runs FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);
CREATE POLICY eval_update_own ON public.evaluation_runs FOR UPDATE TO authenticated USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
CREATE POLICY eval_delete_own ON public.evaluation_runs FOR DELETE TO authenticated USING (auth.uid() = user_id);

-- 9. support_tickets (authenticated users see/create only their own; anonymous may submit ONLY with user_id IS NULL)
DROP POLICY IF EXISTS tickets_select_own ON public.support_tickets;
DROP POLICY IF EXISTS tickets_insert_auth ON public.support_tickets;
DROP POLICY IF EXISTS tickets_insert_anon ON public.support_tickets;
DROP POLICY IF EXISTS tickets_delete_own ON public.support_tickets;
CREATE POLICY tickets_select_own ON public.support_tickets FOR SELECT TO authenticated USING (auth.uid() = user_id);
CREATE POLICY tickets_insert_auth ON public.support_tickets FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);
CREATE POLICY tickets_insert_anon ON public.support_tickets FOR INSERT TO anon WITH CHECK (user_id IS NULL);
CREATE POLICY tickets_delete_own ON public.support_tickets FOR DELETE TO authenticated USING (auth.uid() = user_id);

-- 10. policy_acceptances (immutable audit records per user; owner may read/insert, no client UPDATE)
DROP POLICY IF EXISTS policy_select_own ON public.policy_acceptances;
DROP POLICY IF EXISTS policy_insert_own ON public.policy_acceptances;
DROP POLICY IF EXISTS policy_delete_own ON public.policy_acceptances;
CREATE POLICY policy_select_own ON public.policy_acceptances FOR SELECT TO authenticated USING (auth.uid() = user_id);
CREATE POLICY policy_insert_own ON public.policy_acceptances FOR INSERT TO authenticated WITH CHECK (auth.uid() = user_id);
CREATE POLICY policy_delete_own ON public.policy_acceptances FOR DELETE TO authenticated USING (auth.uid() = user_id);

-- 11. account_deletion_audit (NO client access; backend service_role only)
REVOKE ALL ON TABLE public.account_deletion_audit FROM anon, authenticated;

-- 12. Private Storage Bucket for Uploaded Documents (NEVER public)
INSERT INTO storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
VALUES (
    'nexadocs-files',
    'nexadocs-files',
    FALSE,
    52428800,
    ARRAY['application/pdf', 'text/plain']
)
ON CONFLICT (id) DO UPDATE
SET public = FALSE,
    file_size_limit = EXCLUDED.file_size_limit,
    allowed_mime_types = EXCLUDED.allowed_mime_types;

-- Storage RLS: object paths MUST start with `<auth.uid()>/`
DROP POLICY IF EXISTS storage_docs_select_own ON storage.objects;
DROP POLICY IF EXISTS storage_docs_insert_own ON storage.objects;
DROP POLICY IF EXISTS storage_docs_update_own ON storage.objects;
DROP POLICY IF EXISTS storage_docs_delete_own ON storage.objects;

CREATE POLICY storage_docs_select_own ON storage.objects
    FOR SELECT TO authenticated
    USING (bucket_id = 'nexadocs-files' AND (storage.foldername(name))[1] = auth.uid()::text);

CREATE POLICY storage_docs_insert_own ON storage.objects
    FOR INSERT TO authenticated
    WITH CHECK (bucket_id = 'nexadocs-files' AND (storage.foldername(name))[1] = auth.uid()::text);

CREATE POLICY storage_docs_update_own ON storage.objects
    FOR UPDATE TO authenticated
    USING (bucket_id = 'nexadocs-files' AND (storage.foldername(name))[1] = auth.uid()::text)
    WITH CHECK (bucket_id = 'nexadocs-files' AND (storage.foldername(name))[1] = auth.uid()::text);

CREATE POLICY storage_docs_delete_own ON storage.objects
    FOR DELETE TO authenticated
    USING (bucket_id = 'nexadocs-files' AND (storage.foldername(name))[1] = auth.uid()::text);
