import { NextResponse, type NextRequest } from "next/server";
import { requireApiUser } from "@/lib/auth/server";
import { isValidUuid } from "@/lib/auth/validation";
import { classifyDbError, logSafePgError } from "@/lib/db/errors";
import { verifySameOrigin } from "@/lib/security/origin";
import {
  assertOwnedStoragePath,
  getStorageBucketName,
} from "@/lib/storage/documents";

export async function GET(
  _request: NextRequest,
  context: { params: Promise<{ id: string }> },
) {
  const auth = await requireApiUser();
  if (!auth.ok) return auth.response;

  const { id: docId } = await context.params;
  if (!isValidUuid(docId)) {
    return NextResponse.json({ error: "Invalid document identifier." }, { status: 400 });
  }

  const { data: doc, error: docErr } = await auth.supabase
    .from("documents")
    .select(
      "id, user_id, file_name, file_type, file_size_bytes, status, num_pages, num_chunks, error_message, created_at, updated_at",
    )
    .eq("id", docId)
    .eq("user_id", auth.user.id)
    .maybeSingle();

  if (docErr || !doc || doc.user_id !== auth.user.id) {
    return NextResponse.json({ error: "Document not found." }, { status: 404 });
  }

  const { data: chunks, error: chErr } = await auth.supabase
    .from("document_chunks")
    .select("id, chunk_code, chunk_index, page_number, source_location, content, token_estimate")
    .eq("document_id", docId)
    .eq("user_id", auth.user.id)
    .order("chunk_index", { ascending: true })
    .limit(50);

  if (chErr) {
    logSafePgError("document_chunks.select", chErr);
  }

  return NextResponse.json({ document: doc, chunks: chunks ?? [] });
}

export async function DELETE(
  request: NextRequest,
  context: { params: Promise<{ id: string }> },
) {
  const originError = verifySameOrigin(request);
  if (originError) return originError;

  const auth = await requireApiUser();
  if (!auth.ok) return auth.response;

  const { id: docId } = await context.params;
  if (!isValidUuid(docId)) {
    return NextResponse.json({ error: "Invalid document identifier." }, { status: 400 });
  }

  const { data: doc, error: docErr } = await auth.supabase
    .from("documents")
    .select("id, user_id, file_name, storage_path")
    .eq("id", docId)
    .eq("user_id", auth.user.id)
    .maybeSingle();

  if (docErr || !doc || doc.user_id !== auth.user.id) {
    return NextResponse.json({ error: "Document not found or access denied." }, { status: 404 });
  }

  const bucket = getStorageBucketName();
  const storagePath = String(doc.storage_path ?? "");
  try {
    assertOwnedStoragePath(auth.user.id, storagePath);
  } catch {
    return NextResponse.json({ error: "Unauthorized storage path." }, { status: 403 });
  }

  // Delete Storage object FIRST (abort DB delete on unexpected failure to prevent orphans)
  const { error: stErr } = await auth.supabase.storage.from(bucket).remove([storagePath]);
  if (stErr) {
    const low = String(stErr.message ?? "").toLowerCase();
    const isNotFound = low.includes("not found") || low.includes("no such object");
    if (!isNotFound) {
      logSafePgError("storage.remove", stErr);
      return NextResponse.json(
        { error: "Could not delete file from private storage. Document record preserved." },
        { status: 500 },
      );
    }
  }

  const { error: delErr } = await auth.supabase
    .from("documents")
    .delete()
    .eq("id", docId)
    .eq("user_id", auth.user.id);

  if (delErr) {
    logSafePgError("documents.delete", delErr);
    return NextResponse.json(
      { error: classifyDbError(delErr, "delete document record") },
      { status: 500 },
    );
  }

  return NextResponse.json({ deleted: true, id: docId });
}
