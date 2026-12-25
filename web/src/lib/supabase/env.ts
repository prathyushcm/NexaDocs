/**
 * Validated public Supabase configuration shared by browser, server, and proxy helpers.
 *
 * Security invariants:
 * - Reads ONLY `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY`
 *   (accepts no `service_role` or `sb_secret_` key).
 * - Never logs or exposes key contents in errors.
 */

const DEFAULT_STORAGE_BUCKET = "nexadocs-files";

function looksLikeServiceRoleKey(key: string): boolean {
  if (!key) return false;
  if (key.startsWith("sb_secret_")) return true;

  const parts = key.split(".");
  if (parts.length !== 3) return false;

  try {
    const base64 = parts[1].replace(/-/g, "+").replace(/_/g, "/");
    const padded = base64 + "=".repeat((4 - (base64.length % 4)) % 4);
    const decoded =
      typeof atob === "function"
        ? atob(padded)
        : Buffer.from(padded, "base64").toString("utf8");
    const payload: unknown = JSON.parse(decoded);
    return (
      typeof payload === "object" &&
      payload !== null &&
      "role" in payload &&
      (payload as { role?: unknown }).role === "service_role"
    );
  } catch {
    return false;
  }
}

export interface PublicSupabaseConfig {
  url: string;
  publishableKey: string;
  storageBucket: string;
}

export function getPublicSupabaseConfig(): PublicSupabaseConfig {
  const url = (process.env.NEXT_PUBLIC_SUPABASE_URL ?? "").trim().replace(/\/+$/, "");
  const publishableKey = (process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY ?? "").trim();
  const storageBucket =
    (process.env.NEXT_PUBLIC_SUPABASE_STORAGE_BUCKET ?? "").trim() ||
    DEFAULT_STORAGE_BUCKET;

  if (!url || !publishableKey) {
    throw new Error(
      "Missing NEXT_PUBLIC_SUPABASE_URL or NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY environment variables.",
    );
  }

  if (looksLikeServiceRoleKey(publishableKey)) {
    throw new Error(
      "Refusing to initialize Supabase client with a service_role/secret key. Configure the public publishable/anon key instead.",
    );
  }

  return { url, publishableKey, storageBucket };
}

export function isSupabaseEnvConfigured(): boolean {
  try {
    getPublicSupabaseConfig();
    return true;
  } catch {
    return false;
  }
}
