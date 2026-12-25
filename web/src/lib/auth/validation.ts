import { z } from "zod";

export const UUID_RE =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export const EMAIL_RE = /^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$/;

export const PRIVACY_POLICY_VERSION =
  process.env.NEXT_PUBLIC_PRIVACY_POLICY_VERSION?.trim() || "1.0.0";

export function isValidUuid(value: string | null | undefined): value is string {
  return typeof value === "string" && UUID_RE.test(value.trim());
}

export function sanitizeRedirectPath(
  raw: string | null | undefined,
  fallback = "/dashboard",
): string {
  const value = (raw ?? "").trim();
  if (
    !value ||
    !value.startsWith("/") ||
    value.startsWith("//") ||
    value.includes("\\") ||
    /[\r\n\0]/.test(value)
  ) {
    return fallback;
  }
  return value;
}

export function validateEmailAddress(email: string): {
  ok: boolean;
  value: string;
  error?: string;
} {
  const normalized = (email ?? "").trim().toLowerCase();
  if (!normalized || normalized.length > 254 || !EMAIL_RE.test(normalized)) {
    return {
      ok: false,
      value: normalized,
      error: "Please enter a valid email address.",
    };
  }
  return { ok: true, value: normalized };
}

export function validatePasswordStrength(password: string): {
  ok: boolean;
  error?: string;
} {
  if (!password || password.length < 8) {
    return {
      ok: false,
      error: "Password must be at least 8 characters long.",
    };
  }
  if (password.length > 128) {
    return {
      ok: false,
      error: "Password must be 128 characters or fewer.",
    };
  }
  if (!/[A-Z]/.test(password) || !/[a-z]/.test(password) || !/[0-9]/.test(password)) {
    return {
      ok: false,
      error:
        "Password must include at least one uppercase letter, one lowercase letter, and one number.",
    };
  }
  return { ok: true };
}

export function validateFullName(name: string): {
  ok: boolean;
  value: string;
  error?: string;
} {
  const trimmed = (name ?? "").trim();
  if (trimmed.length < 2 || trimmed.length > 100) {
    return {
      ok: false,
      value: trimmed,
      error: "Full name must be between 2 and 100 characters.",
    };
  }
  return { ok: true, value: trimmed };
}

export function classifyAuthError(rawMessage: string | null | undefined): string {
  const low = (rawMessage ?? "").toLowerCase();
  if (
    low.includes("invalid login credentials") ||
    low.includes("invalid credentials") ||
    low.includes("invalid email or password")
  ) {
    return "Invalid email address or password.";
  }
  if (
    low.includes("email not confirmed") ||
    low.includes("not verified") ||
    low.includes("confirm your email")
  ) {
    return "Please confirm your email address using the verification link sent to your inbox before signing in.";
  }
  if (
    low.includes("already registered") ||
    low.includes("already exists") ||
    low.includes("user already")
  ) {
    return "An account with this email address already exists.";
  }
  if (
    low.includes("rate limit") ||
    low.includes("too many requests") ||
    low.includes("over_email_send_rate_limit") ||
    low.includes("429")
  ) {
    return "Too many requests. Please wait a few minutes and try again.";
  }
  if (
    low.includes("jwt expired") ||
    low.includes("token is expired") ||
    low.includes("invalid jwt") ||
    low.includes("refresh token not found")
  ) {
    return "Your session has expired. Please sign in again.";
  }
  if (
    low.includes("otp_expired") ||
    low.includes("pkce") ||
    low.includes("code verifier") ||
    low.includes("invalid or expired") ||
    low.includes("invalid auth code")
  ) {
    return "This verification or password reset link is invalid or has expired. Please request a new email.";
  }
  if (low.includes("password") || low.includes("weak")) {
    return "Password does not meet security requirements (8+ chars, uppercase, lowercase, and number).";
  }
  if (
    low.includes("fetch failed") ||
    low.includes("network") ||
    low.includes("timeout") ||
    low.includes("connect")
  ) {
    return "Could not reach Supabase right now. Please check your connection and try again.";
  }
  return "Authentication request failed. Please check your details and try again.";
}

export function getInitials(name: string, email: string): string {
  const source = name.trim() || email.split("@")[0] || "N";
  const parts = source.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
  }
  return source.slice(0, 2).toUpperCase();
}

export const profileUpdateSchema = z.object({
  full_name: z.string().trim().min(2).max(100),
});

export const preferencesUpdateSchema = z
  .object({
    pref_top_k: z.number().int().min(1).max(12),
    pref_min_score: z.number().min(0).max(1),
    pref_chunk_size: z.number().int().min(200).max(2000),
    pref_chunk_overlap: z.number().int().min(0).max(1950),
  })
  .refine((data) => data.pref_chunk_overlap < data.pref_chunk_size, {
    message: "Chunk overlap must be strictly less than chunk size.",
    path: ["pref_chunk_overlap"],
  });
