import { NextResponse, type NextRequest } from "next/server";
import { requireApiUser, loadOrBootstrapProfile } from "@/lib/auth/server";
import { isValidUuid } from "@/lib/auth/validation";
import { classifyDbError, logSafePgError } from "@/lib/db/errors";
import {
  EmbeddingServiceError,
  formatPgVectorLiteral,
  RemoteFastApiEmbeddingProvider,
} from "@/lib/embeddings/service-client";
import {
  DocumentLoadError,
  loadDocumentBytes,
} from "@/lib/ingestion/document-loader";
import { splitDocuments } from "@/lib/ingestion/text-splitter";
import { verifySameOrigin } from "@/lib/security/origin";
import { checkRateLimit } from "@/lib/security/rate-limit";
import {
  assertOwnedStoragePath,
  computeSha256,
  getStorageBucketName,
  validateFileBytes,
} from "@/lib/storage/documents";

export const maxDuration = 60;

const BATCH_SIZE = 50;

export async function POST(
  request: NextRequest,
  context: { params: Promise<{ id: string }> },
) {
  const originError = verifySameOrigin(request);
  if (originError) return originError;

  const auth = await requireApiUser();
  if (!auth.ok) return auth.response;
  const { supabase, user } = auth;

  const { id: docId } = await context.params;
  if (!isValidUuid(docId)) {
    return NextResponse.json({ error: "Invalid document identifier." }, { status: 400 });
  }

  const limit = checkRateLimit(`process:${user.id}`, 20, 60_000);
  if (!limit.allowed) {
    return NextResponse.json(
      { error: "Too many processing requests. Please wait a moment." },
      { status: 429, headers: { "Retry-After": String(limit.retryAfterSeconds) } },
    );
  }

  let isReindex = false;
  try {
    const body = (await request.json().catch(() => ({}))) as { reindex?: unknown };
    isReindex = body.reindex === true;
  } catch {
    isReindex = false;
  }

  const { data: doc, error: docErr } = await supabase
    .from("documents")
    .select("id, user_id, file_name, file_type, storage_path, status, sha256_hash, num_pages, num_chunks")
    .eq("id", docId)
    .eq("user_id", user.id)
    .maybeSingle();

  if (docErr || !doc || doc.user_id !== user.id) {
    return NextResponse.json(
      { error: "Document not found or access denied." },
      { status: 404 },
    );
  }

  const bucket = getStorageBucketName();
  let storagePath = "";
  try {
    storagePath = String(doc.storage_path ?? "");
    assertOwnedStoragePath(user.id, storagePath);
  } catch {
    return NextResponse.json({ error: "Unauthorized storage path." }, { status: 403 });
  }

  const profile = await loadOrBootstrapProfile(supabase, user);
  const now = () => new Date().toISOString();

  // Create processing job row (matches live document_processing_jobs schema)
  let jobId: string | null = null;
  try {
    const { data: prevJob } = await supabase
      .from("document_processing_jobs")
      .select("attempts")
      .eq("document_id", docId)
      .eq("user_id", user.id)
      .order("created_at", { ascending: false })
      .limit(1)
      .maybeSingle();

    const attempts = Number(prevJob?.attempts ?? 0) + 1;
    const { data: createdJob } = await supabase
      .from("document_processing_jobs")
      .insert({
        document_id: docId,
        user_id: user.id,
        stage: "validating",
        progress: 0.1,
        attempts,
        started_at: now(),
        created_at: now(),
        updated_at: now(),
      })
      .select("id")
      .maybeSingle();
    jobId = createdJob?.id ? String(createdJob.id) : null;
  } catch {
    jobId = null;
  }

  async function updateJob(
    stage: string,
    progress: number,
    errorSummary?: string,
    completed = false,
  ) {
    if (!jobId) return;
    const { error: jobErr } = await supabase
      .from("document_processing_jobs")
      .update({
        stage,
        progress: Math.min(Math.max(progress, 0), 1),
        ...(errorSummary !== undefined ? { error_summary: errorSummary.slice(0, 1000) } : {}),
        ...(completed ? { completed_at: now() } : {}),
        updated_at: now(),
      })
      .eq("id", jobId)
      .eq("user_id", user.id);
    if (jobErr) {
      logSafePgError("document_processing_jobs.update", jobErr);
    }
  }

  async function failDoc(message: string, httpStatus = 422, preserveReady = false) {
    if (!preserveReady) {
      const { error: docFailErr } = await supabase
        .from("documents")
        .update({
          status: "failed",
          num_chunks: 0,
          error_message: message.slice(0, 500),
          updated_at: now(),
        })
        .eq("id", docId)
        .eq("user_id", user.id);
      if (docFailErr) logSafePgError("documents.fail_update", docFailErr);
    } else {
      const { error: docWarnErr } = await supabase
        .from("documents")
        .update({
          status: "ready",
          error_message: message.slice(0, 500),
          updated_at: now(),
        })
        .eq("id", docId)
        .eq("user_id", user.id);
      if (docWarnErr) logSafePgError("documents.preserve_ready_update", docWarnErr);
    }
    await updateJob("failed", 0, message, true);
    return NextResponse.json({ error: message }, { status: httpStatus });
  }

  try {
    // 1. Download file from private Storage using authenticated user session
    const { data: blob, error: dlErr } = await auth.supabase.storage
      .from(bucket)
      .download(storagePath);

    if (dlErr || !blob) {
      logSafePgError("storage.download", dlErr);
      return await failDoc("Could not retrieve the uploaded file from private storage.", 500);
    }

    const bytes = new Uint8Array(await blob.arrayBuffer());
    const fileValidation = validateFileBytes(String(doc.file_name), bytes);
    if (!fileValidation.ok) {
      // Remove invalid/spoofed object from Storage so bad files don't linger
      await auth.supabase.storage.from(bucket).remove([storagePath]).catch(() => {});
      return await failDoc(fileValidation.error, 400);
    }

    const fileHash = computeSha256(bytes);

    // 2. Deduplicate by SHA-256 within this user's workspace (skip on explicit re-index)
    if (!isReindex) {
      const { data: dupRows } = await auth.supabase
        .from("documents")
        .select("id, file_name, status")
        .eq("user_id", auth.user.id)
        .eq("sha256_hash", fileHash)
        .neq("id", docId);

      const dup = (dupRows ?? []).find((r) => r.status !== "failed");
      if (dup) {
        await updateJob("duplicate", 1, `Duplicate of ${String(dup.file_name)}`, true);
        await auth.supabase
          .from("documents")
          .update({
            status: "failed",
            error_message: `Duplicate content: already indexed as '${String(dup.file_name)}'.`,
            updated_at: now(),
          })
          .eq("id", docId)
          .eq("user_id", auth.user.id);
        return NextResponse.json(
          {
            duplicate: true,
            error: `Duplicate document detected. Identical content already exists as '${String(dup.file_name)}'.`,
          },
          { status: 409 },
        );
      }
    }

    // 3. Mark processing, extract text, clean, and chunk (defaults: 650 / 120)
    await auth.supabase
      .from("documents")
      .update({
        status: "processing",
        mime_type: fileValidation.mimeType,
        sha256_hash: fileHash,
        error_message: null,
        updated_at: now(),
      })
      .eq("id", docId)
      .eq("user_id", auth.user.id);

    await updateJob("extracting", 0.25);
    const segments = await loadDocumentBytes(bytes, String(doc.file_name), docId);
    const numPages = Math.max(
      ...segments.map((s) => s.totalPages),
      segments.length,
    );

    await updateJob("chunking", 0.45);
    const chunks = splitDocuments(
      segments,
      profile.prefChunkSize,
      profile.prefChunkOverlap,
    );
    if (chunks.length === 0) {
      throw new DocumentLoadError(
        `No usable text chunks could be created from '${String(doc.file_name)}'.`,
      );
    }

    // 4. Generate 384-dim L2-normalized embeddings BEFORE modifying stored chunks
    await updateJob("embedding", 0.7);
    const embedder = new RemoteFastApiEmbeddingProvider();
    const vectors = await embedder.embedDocuments(chunks.map((c) => c.content));
    const vecLiterals = vectors.map((v) => formatPgVectorLiteral(v));

    // 5. Snapshot existing chunks/embeddings on re-index so transient DB failures can restore
    const wasReady = isReindex && doc.status === "ready";
    let backupChunks: Record<string, unknown>[] = [];
    let backupEmbeddings: Record<string, unknown>[] = [];
    if (wasReady) {
      const [{ data: prevCh }, { data: prevEmb }] = await Promise.all([
        supabase
          .from("document_chunks")
          .select("id, document_id, user_id, chunk_code, chunk_index, page_number, source_location, content, token_estimate")
          .eq("document_id", docId)
          .eq("user_id", user.id),
        supabase
          .from("document_embeddings")
          .select("chunk_id, document_id, user_id, model_name, embedding_dim, embedding")
          .eq("document_id", docId)
          .eq("user_id", user.id),
      ]);
      if (Array.isArray(prevCh) && Array.isArray(prevEmb) && prevCh.length <= 500) {
        backupChunks = prevCh as Record<string, unknown>[];
        backupEmbeddings = prevEmb as Record<string, unknown>[];
      }
    }

    // 6. Replace chunks & embeddings idempotently (rollback/restore on error)
    await updateJob("indexing", 0.9);
    const { error: delErr } = await auth.supabase
      .from("document_chunks")
      .delete()
      .eq("document_id", docId)
      .eq("user_id", auth.user.id);

    if (delErr) {
      logSafePgError("document_chunks.delete", delErr);
      return await failDoc(classifyDbError(delErr, "clear existing chunks"), 500, wasReady);
    }

    try {
      const insertedIdByIndex = new Map<number, string>();
      const chunkPayloads = chunks.map((ch) => ({
        document_id: docId,
        user_id: auth.user.id,
        chunk_code: ch.chunkCode,
        chunk_index: ch.chunkIndex,
        page_number: ch.pageNumber,
        source_location: ch.sourceLocation,
        content: ch.content,
        token_estimate: ch.tokenEstimate,
      }));

      for (let start = 0; start < chunkPayloads.length; start += BATCH_SIZE) {
        const batch = chunkPayloads.slice(start, start + BATCH_SIZE);
        const { data: insertedRows, error: insChunkErr } = await auth.supabase
          .from("document_chunks")
          .insert(batch)
          .select("id, chunk_index");

        if (insChunkErr || !insertedRows || insertedRows.length !== batch.length) {
          logSafePgError("document_chunks.insert", insChunkErr);
          throw new Error(classifyDbError(insChunkErr, "store document chunks"));
        }
        for (const r of insertedRows) {
          insertedIdByIndex.set(Number(r.chunk_index), String(r.id));
        }
      }

      const embPayloads = chunks.map((ch, idx) => {
        const cid = insertedIdByIndex.get(ch.chunkIndex);
        if (!cid) throw new Error(`Missing chunk UUID for chunk index ${ch.chunkIndex}.`);
        return {
          chunk_id: cid,
          document_id: docId,
          user_id: auth.user.id,
          model_name: embedder.metadata.modelName,
          embedding_dim: embedder.metadata.dimension,
          embedding: vecLiterals[idx],
        };
      });

      for (let start = 0; start < embPayloads.length; start += BATCH_SIZE) {
        const batch = embPayloads.slice(start, start + BATCH_SIZE);
        const { error: insEmbErr } = await auth.supabase
          .from("document_embeddings")
          .insert(batch);

        if (insEmbErr) {
          logSafePgError("document_embeddings.insert", insEmbErr);
          throw new Error(classifyDbError(insEmbErr, "store document embeddings"));
        }
      }
    } catch (indexErr) {
      // Roll back partial chunks (cascades embeddings)
      await auth.supabase
        .from("document_chunks")
        .delete()
        .eq("document_id", docId)
        .eq("user_id", auth.user.id);

      // Best-effort restore of previous ready index
      if (backupChunks.length > 0 && backupEmbeddings.length === backupChunks.length) {
        let restored = true;
        for (let start = 0; start < backupChunks.length; start += BATCH_SIZE) {
          const { error: rChErr } = await supabase
            .from("document_chunks")
            .insert(backupChunks.slice(start, start + BATCH_SIZE));
          if (rChErr) {
            logSafePgError("document_chunks.restore", rChErr);
            restored = false;
            break;
          }
        }
        if (restored) {
          for (let start = 0; start < backupEmbeddings.length; start += BATCH_SIZE) {
            const { error: rEmErr } = await supabase
              .from("document_embeddings")
              .insert(backupEmbeddings.slice(start, start + BATCH_SIZE));
            if (rEmErr) {
              logSafePgError("document_embeddings.restore", rEmErr);
              restored = false;
              break;
            }
          }
        }
        if (restored) {
          const baseMsg = indexErr instanceof Error ? indexErr.message : "Re-indexing failed.";
          return await failDoc(`${baseMsg} Previous index was restored.`, 500, true);
        }
      }
      throw indexErr;
    }

    const { error: readyErr } = await auth.supabase
      .from("documents")
      .update({
        status: "ready",
        mime_type: fileValidation.mimeType,
        sha256_hash: fileHash,
        num_pages: numPages,
        num_chunks: chunks.length,
        error_message: null,
        updated_at: now(),
      })
      .eq("id", docId)
      .eq("user_id", auth.user.id);
    if (readyErr) {
      logSafePgError("documents.ready_update", readyErr);
    }

    await updateJob("ready", 1, undefined, true);

    return NextResponse.json({
      success: true,
      documentId: docId,
      numPages,
      numChunks: chunks.length,
      status: "ready",
    });
  } catch (err) {
    if (err instanceof DocumentLoadError) {
      return await failDoc(err.message, 422);
    }
    if (err instanceof EmbeddingServiceError) {
      return await failDoc(err.message, 503);
    }
    const msg = err instanceof Error ? err.message : "Unexpected document processing failure.";
    return await failDoc(msg, 500);
  }
}
