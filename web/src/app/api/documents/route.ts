import { NextResponse } from "next/server";
import { requireApiUser } from "@/lib/auth/server";
import { classifyDbError, logSafePgError } from "@/lib/db/errors";
import { formatFileSize } from "@/lib/storage/documents";

export async function GET() {
  const auth = await requireApiUser();
  if (!auth.ok) return auth.response;

  const { data, error } = await auth.supabase
    .from("documents")
    .select(
      "id, user_id, file_name, file_type, storage_path, file_size_bytes, status, mime_type, sha256_hash, num_pages, num_chunks, error_message, created_at, updated_at",
    )
    .eq("user_id", auth.user.id)
    .order("created_at", { ascending: false });

  if (error) {
    logSafePgError("documents.list", error);
    return NextResponse.json(
      { error: classifyDbError(error, "list documents") },
      { status: 500 },
    );
  }

  const documents = (data ?? [])
    .filter((row) => row.user_id === auth.user.id)
    .map((row) => ({
      id: String(row.id),
      fileName: String(row.file_name ?? ""),
      fileType: String(row.file_type ?? "").toLowerCase(),
      fileSizeBytes: Number(row.file_size_bytes ?? 0),
      fileSizeDisplay: formatFileSize(Number(row.file_size_bytes ?? 0)),
      status: String(row.status ?? "uploaded"),
      numPages: Number(row.num_pages ?? 0),
      numChunks: Number(row.num_chunks ?? 0),
      errorMessage: row.error_message ? String(row.error_message) : null,
      createdAt: String(row.created_at ?? ""),
      updatedAt: String(row.updated_at ?? ""),
    }));

  return NextResponse.json({ documents });
}
