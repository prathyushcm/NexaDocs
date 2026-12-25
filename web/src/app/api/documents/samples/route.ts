import { randomBytes, randomUUID } from "node:crypto";
import { readdir, readFile } from "node:fs/promises";
import path from "node:path";
import { NextResponse, type NextRequest } from "next/server";
import { requireApiUser } from "@/lib/auth/server";
import { verifySameOrigin } from "@/lib/security/origin";
import {
  assertOwnedStoragePath,
  computeSha256,
  getStorageBucketName,
  sanitizeFilename,
} from "@/lib/storage/documents";

const SAMPLE_DIR = path.resolve(process.cwd(), "..", "sample_data");

export async function GET() {
  try {
    const entries = (await readdir(SAMPLE_DIR)).filter(
      (f) => f.toLowerCase().endsWith(".txt") && f.toLowerCase() !== "readme.txt",
    );
    return NextResponse.json({ available: entries.length > 0, count: entries.length });
  } catch {
    return NextResponse.json({ available: false, count: 0 });
  }
}

export async function POST(request: NextRequest) {
  const originError = verifySameOrigin(request);
  if (originError) return originError;

  const auth = await requireApiUser();
  if (!auth.ok) return auth.response;

  let entries: string[] = [];
  try {
    entries = (await readdir(SAMPLE_DIR))
      .filter((f) => f.toLowerCase().endsWith(".txt") && f.toLowerCase() !== "readme.txt")
      .sort();
  } catch {
    return NextResponse.json(
      { error: "Sample corpus files are not bundled in this runtime environment." },
      { status: 404 },
    );
  }

  const { data: existingDocs } = await auth.supabase
    .from("documents")
    .select("sha256_hash, status")
    .eq("user_id", auth.user.id);

  const existingHashes = new Set(
    (existingDocs ?? [])
      .filter((r) => r.status !== "failed" && r.sha256_hash)
      .map((r) => String(r.sha256_hash).toLowerCase()),
  );

  const bucket = getStorageBucketName();
  const created: { id: string; fileName: string }[] = [];
  let skipped = 0;

  for (const name of entries) {
    const safeBase = path.basename(name);
    const fullPath = path.resolve(SAMPLE_DIR, safeBase);
    if (!fullPath.startsWith(SAMPLE_DIR)) continue;

    const bytes = new Uint8Array(await readFile(fullPath));
    const hash = computeSha256(bytes);
    if (existingHashes.has(hash)) {
      skipped += 1;
      continue;
    }

    const docId = randomUUID();
    const storagePath = `${auth.user.id}/${randomBytes(6).toString("hex")}_${sanitizeFilename(safeBase)}`;
    assertOwnedStoragePath(auth.user.id, storagePath);

    const { error: upErr } = await auth.supabase.storage
      .from(bucket)
      .upload(storagePath, bytes, { contentType: "text/plain", upsert: false });
    if (upErr) continue;

    const now = new Date().toISOString();
    const { error: dbErr } = await auth.supabase.from("documents").insert({
      id: docId,
      user_id: auth.user.id,
      file_name: safeBase,
      file_type: "txt",
      storage_path: storagePath,
      file_size_bytes: bytes.byteLength,
      status: "uploaded",
      mime_type: "text/plain",
      sha256_hash: hash,
      created_at: now,
      updated_at: now,
    });

    if (dbErr) {
      await auth.supabase.storage.from(bucket).remove([storagePath]).catch(() => {});
      continue;
    }
    created.push({ id: docId, fileName: safeBase });
  }

  return NextResponse.json({ created, skipped });
}
