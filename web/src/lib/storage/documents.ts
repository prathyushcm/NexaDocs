import { createHash } from "node:crypto";
import path from "node:path";
import { isValidUuid } from "../auth/validation.ts";

export const ALLOWED_EXTENSIONS = new Set([".pdf", ".txt"]);
export const DEFAULT_MAX_FILE_SIZE_MB = Math.max(
  1,
  Number.parseInt(process.env.MAX_FILE_SIZE_MB ?? "50", 10) || 50,
);

export const MIME_BY_EXT: Record<string, string> = {
  ".pdf": "application/pdf",
  ".txt": "text/plain",
};

export function sanitizeFilename(filename: string): string {
  const base = path.posix.basename(filename.replace(/\\/g, "/"));
  const ext = path.posix.extname(base).toLowerCase();
  const stem = base.slice(0, base.length - ext.length);
  const safeStem =
    stem.replace(/[^a-zA-Z0-9._-]+/g, "_").replace(/^[._-]+|[._-]+$/g, "") ||
    "document";
  return `${safeStem.slice(0, 120)}${ext}`;
}

export function computeSha256(bytes: Uint8Array): string {
  return createHash("sha256").update(bytes).digest("hex");
}

export function formatFileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 ** 2) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(2)} MB`;
  return `${(bytes / 1024 ** 3).toFixed(2)} GB`;
}

export function validateFileMetadata(
  filename: string,
  sizeBytes: number,
  maxSizeMb: number = DEFAULT_MAX_FILE_SIZE_MB,
): { ok: true; ext: ".pdf" | ".txt"; mimeType: string } | { ok: false; error: string } {
  const base = path.posix.basename(filename.replace(/\\/g, "/"));
  const ext = path.posix.extname(base).toLowerCase();
  if (!ALLOWED_EXTENSIONS.has(ext)) {
    return {
      ok: false,
      error: `Unsupported file type '${ext || "unknown"}'. Allowed formats: .pdf, .txt.`,
    };
  }
  if (!Number.isFinite(sizeBytes) || sizeBytes <= 0) {
    return { ok: false, error: "The uploaded file is empty (0 bytes)." };
  }
  const maxBytes = maxSizeMb * 1024 * 1024;
  if (sizeBytes > maxBytes) {
    return {
      ok: false,
      error: `File exceeds the maximum allowed size of ${maxSizeMb} MB (${formatFileSize(sizeBytes)}).`,
    };
  }
  return {
    ok: true,
    ext: ext as ".pdf" | ".txt",
    mimeType: MIME_BY_EXT[ext] ?? "application/octet-stream",
  };
}

export function validateFileBytes(
  filename: string,
  bytes: Uint8Array,
  maxSizeMb: number = DEFAULT_MAX_FILE_SIZE_MB,
): { ok: true; ext: ".pdf" | ".txt"; mimeType: string } | { ok: false; error: string } {
  const meta = validateFileMetadata(filename, bytes.byteLength, maxSizeMb);
  if (!meta.ok) return meta;

  const head = bytes.subarray(0, Math.min(1024, bytes.byteLength));
  if (meta.ext === ".pdf") {
    const headerStr = Buffer.from(head).toString("latin1");
    if (!headerStr.includes("%PDF-")) {
      return {
        ok: false,
        error: "Invalid PDF file signature. Upload a valid PDF document.",
      };
    }
  } else if (meta.ext === ".txt") {
    const hasNull = head.includes(0);
    const sig2 = head.length >= 2 ? Buffer.from(head.subarray(0, 2)).toString("latin1") : "";
    const sig4 = head.length >= 4 ? Buffer.from(head.subarray(0, 4)).toString("latin1") : "";
    if (
      hasNull ||
      sig2 === "MZ" ||
      sig4 === "\x7fELF" ||
      sig4 === "\xca\xfe\xba\xbe" ||
      sig4 === "PK\x03\x04"
    ) {
      return {
        ok: false,
        error: "Invalid TXT file content. Binary or executable files are not allowed.",
      };
    }
  }
  return meta;
}

export function assertOwnedStoragePath(userId: string, storagePath: string): void {
  if (!isValidUuid(userId)) {
    throw new Error("Invalid authenticated user identifier.");
  }
  const cleaned = String(storagePath ?? "");
  const segments = cleaned.split("/");
  if (
    !cleaned ||
    cleaned.includes("\\") ||
    cleaned.startsWith("/") ||
    segments.includes("..") ||
    segments.includes("") ||
    !cleaned.startsWith(`${userId}/`)
  ) {
    throw new Error("Unauthorized storage path access blocked.");
  }
}

export function getStorageBucketName(): string {
  return (process.env.NEXT_PUBLIC_SUPABASE_STORAGE_BUCKET ?? "").trim() || "nexadocs-files";
}
