import { NextResponse, type NextRequest } from "next/server";
import { requireApiUser } from "@/lib/auth/server";
import { isValidUuid } from "@/lib/auth/validation";
import { logSafePgError } from "@/lib/db/errors";
import {
  assertOwnedStoragePath,
  getStorageBucketName,
} from "@/lib/storage/documents";

/**
 * Generates a short-lived (60s) signed download URL strictly after verifying
 * user ownership of both `public.documents` row and Storage object path.
 */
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

  const { data: doc, error } = await auth.supabase
    .from("documents")
    .select("id, user_id, file_name, storage_path")
    .eq("id", docId)
    .eq("user_id", auth.user.id)
    .maybeSingle();

  if (error || !doc || doc.user_id !== auth.user.id) {
    return NextResponse.json({ error: "Document not found or access denied." }, { status: 404 });
  }

  const storagePath = String(doc.storage_path ?? "");
  try {
    assertOwnedStoragePath(auth.user.id, storagePath);
  } catch {
    return NextResponse.json({ error: "Unauthorized storage path." }, { status: 403 });
  }

  const bucket = getStorageBucketName();
  const { data: signed, error: signErr } = await auth.supabase.storage
    .from(bucket)
    .createSignedUrl(storagePath, 60, { download: String(doc.file_name) });

  if (signErr || !signed?.signedUrl) {
    logSafePgError("storage.createSignedUrl", signErr);
    return NextResponse.json(
      { error: "Could not create a temporary download link." },
      { status: 500 },
    );
  }

  return NextResponse.json({ url: signed.signedUrl, expiresInSeconds: 60 });
}
