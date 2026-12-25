import { randomBytes, randomUUID } from "node:crypto";
import path from "node:path";
import { NextResponse, type NextRequest } from "next/server";
import { z } from "zod";
import { requireApiUser } from "@/lib/auth/server";
import { classifyDbError, logSafePgError } from "@/lib/db/errors";
import { verifySameOrigin } from "@/lib/security/origin";
import { checkRateLimit } from "@/lib/security/rate-limit";
import {
  assertOwnedStoragePath,
  getStorageBucketName,
  sanitizeFilename,
  validateFileMetadata,
} from "@/lib/storage/documents";

const requestSchema = z.object({
  fileName: z.string().trim().min(1).max(255),
  fileSizeBytes: z.number().int().positive(),
});

/**
 * Issues a short-lived signed upload URL for direct browser -> private Supabase
 * Storage upload (`nexadocs-files/<user_id>/<unique_filename>`), bypassing
 * Vercel's 4.5 MB serverless request body limit for files up to 50 MB.
 */
export async function POST(request: NextRequest) {
  const originError = verifySameOrigin(request);
  if (originError) return originError;

  const auth = await requireApiUser();
  if (!auth.ok) return auth.response;

  const limit = checkRateLimit(`upload-url:${auth.user.id}`, 30, 60_000);
  if (!limit.allowed) {
    return NextResponse.json(
      { error: "Too many upload requests. Please wait a moment." },
      { status: 429, headers: { "Retry-After": String(limit.retryAfterSeconds) } },
    );
  }

  let raw: unknown;
  try {
    raw = await request.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON body." }, { status: 400 });
  }

  const parsed = requestSchema.safeParse(raw);
  if (!parsed.success) {
    return NextResponse.json(
      { error: parsed.error.issues[0]?.message ?? "Invalid upload request." },
      { status: 400 },
    );
  }

  const validation = validateFileMetadata(
    parsed.data.fileName,
    parsed.data.fileSizeBytes,
  );
  if (!validation.ok) {
    return NextResponse.json({ error: validation.error }, { status: 400 });
  }

  const docId = randomUUID();
  const safeName = sanitizeFilename(parsed.data.fileName);
  const uniqueName = `${randomBytes(6).toString("hex")}_${safeName}`;
  const storagePath = `${auth.user.id}/${uniqueName}`;
  assertOwnedStoragePath(auth.user.id, storagePath);

  const bucket = getStorageBucketName();
  const { data: signed, error: signErr } = await auth.supabase.storage
    .from(bucket)
    .createSignedUploadUrl(storagePath, { upsert: false });

  if (signErr || !signed) {
    logSafePgError("storage.createSignedUploadUrl", signErr);
    return NextResponse.json(
      { error: "Could not authorize file upload to private storage." },
      { status: 500 },
    );
  }

  const now = new Date().toISOString();
  const { error: insertErr } = await auth.supabase.from("documents").insert({
    id: docId,
    user_id: auth.user.id,
    file_name: path.posix.basename(parsed.data.fileName.replace(/\\/g, "/")),
    file_type: validation.ext.slice(1),
    storage_path: storagePath,
    file_size_bytes: parsed.data.fileSizeBytes,
    status: "uploaded",
    mime_type: validation.mimeType,
    created_at: now,
    updated_at: now,
  });

  if (insertErr) {
    logSafePgError("documents.insert", insertErr);
    return NextResponse.json(
      { error: classifyDbError(insertErr, "register document metadata") },
      { status: 500 },
    );
  }

  return NextResponse.json({
    documentId: docId,
    storagePath,
    token: signed.token,
    mimeType: validation.mimeType,
  });
}
