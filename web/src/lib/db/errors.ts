/**
 * Safe PostgreSQL / PostgREST error classification and secret-redacting log helpers.
 * Mirrors the security guarantees of Python `src/auth/supabase_auth_service.py`.
 */

const EMAIL_RE = /\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b/g;
const JWT_RE = /\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]*/g;
const BEARER_RE = /\bbearer\s+[A-Za-z0-9._\-+/=]+/gi;
const SECRET_KEY_RE = /\b(?:sb_secret_[A-Za-z0-9_-]+|AIza[0-9A-Za-z_-]{20,})\b/g;
const KV_SECRET_RE =
  /\b(password|passwd|access_token|refresh_token|token|secret|api[_-]?key|smtp_password|authorization)\s*([:=])\s*[^\s,;"']+/gi;

export function sanitizeLogText(value: unknown, maxLen = 240): string {
  if (value === null || value === undefined) return "";
  const cleaned = String(value).replace(/[\r\n\t\x00]+/g, " ").trim();
  if (!cleaned) return "";
  return cleaned
    .replace(BEARER_RE, "Bearer [REDACTED]")
    .replace(JWT_RE, "[REDACTED_JWT]")
    .replace(SECRET_KEY_RE, "[REDACTED_KEY]")
    .replace(KV_SECRET_RE, (_m, k: string, sep: string) => `${k}${sep}[REDACTED]`)
    .replace(EMAIL_RE, "[REDACTED_EMAIL]")
    .slice(0, maxLen);
}

export interface PgErrorLike {
  code?: string | null;
  message?: string | null;
  details?: string | null;
  hint?: string | null;
}

export function logSafePgError(context: string, err: unknown): void {
  const e = (err ?? {}) as PgErrorLike;
  console.warn(
    `[nexadocs:${context}] code=${sanitizeLogText(e.code, 32) || "none"} ` +
      `message=${sanitizeLogText(e.message, 200) || "none"} ` +
      `details=${sanitizeLogText(e.details, 200) || "none"} ` +
      `hint=${sanitizeLogText(e.hint, 200) || "none"}`,
  );
}

export function classifyDbError(err: unknown, action: string): string {
  const e = (err ?? {}) as PgErrorLike;
  const code = String(e.code ?? "").toUpperCase();
  const low = `${code} ${String(e.message ?? "")}`.toLowerCase();

  if (code === "42501" || low.includes("row-level security") || low.includes("permission denied")) {
    return `Permission denied while trying to ${action}. Please sign in again.`;
  }
  if (code === "23503" || low.includes("foreign key constraint")) {
    return `Could not link the record while trying to ${action}. Please ensure your profile is initialized.`;
  }
  if (code === "23514" || low.includes("check constraint")) {
    return `One or more fields did not satisfy validation rules while trying to ${action}.`;
  }
  if (code === "23502" || low.includes("not-null constraint")) {
    return `A required field was missing while trying to ${action}.`;
  }
  if (code === "23505" || low.includes("duplicate key value")) {
    return `A duplicate record already exists while trying to ${action}.`;
  }
  if (code === "PGRST301" || low.includes("jwt expired") || low.includes("invalid jwt")) {
    return "Your session has expired. Please sign in again.";
  }
  if (
    code === "PGRST205" ||
    code === "PGRST204" ||
    code === "42P01" ||
    code === "42703" ||
    low.includes("does not exist") ||
    low.includes("could not find the table")
  ) {
    return `Required database table or column is missing while trying to ${action}.`;
  }
  return `Database request failed while trying to ${action}. Please try again later.`;
}
