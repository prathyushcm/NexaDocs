import type { EmailOtpType } from "@supabase/supabase-js";
import { NextResponse, type NextRequest } from "next/server";
import { ensureProfileAndPolicies } from "@/lib/auth/server";
import { sanitizeRedirectPath } from "@/lib/auth/validation";
import { isSupabaseEnvConfigured } from "@/lib/supabase/env";
import { createSupabaseServerClient } from "@/lib/supabase/server";

const ALLOWED_OTP_TYPES = new Set<EmailOtpType>(["signup", "email", "recovery"]);

/**
 * Handles Supabase Auth email confirmation and password recovery redirects:
 * - PKCE flow: `?code=...`
 * - Token-hash flow: `?token_hash=...&type=signup|email|recovery`
 *
 * Strips all verification query parameters immediately on redirect and never
 * logs or forwards tokens in redirect URLs.
 */
export async function GET(request: NextRequest) {
  const { searchParams, origin } = request.nextUrl;
  const code = searchParams.get("code")?.trim() ?? "";
  const tokenHash = searchParams.get("token_hash")?.trim() ?? "";
  const rawType = (searchParams.get("type") ?? "").trim().toLowerCase();
  const nextPath = sanitizeRedirectPath(searchParams.get("next"), "/dashboard");

  if (!isSupabaseEnvConfigured()) {
    return NextResponse.redirect(new URL("/login?error=env_missing", origin));
  }

  const supabase = await createSupabaseServerClient();

  if (searchParams.get("error") || searchParams.get("error_code")) {
    return NextResponse.redirect(new URL("/login?error=link_invalid", origin));
  }

  if (code) {
    const { data, error } = await supabase.auth.exchangeCodeForSession(code);
    if (error || !data.user) {
      return NextResponse.redirect(new URL("/login?error=link_invalid", origin));
    }
    await ensureProfileAndPolicies(supabase, data.user);
    if (nextPath === "/reset-password" || rawType === "recovery") {
      return NextResponse.redirect(new URL("/reset-password", origin));
    }
    return NextResponse.redirect(new URL(nextPath, origin));
  }

  if (tokenHash && ALLOWED_OTP_TYPES.has(rawType as EmailOtpType)) {
    const otpType = rawType as EmailOtpType;
    const { data, error } = await supabase.auth.verifyOtp({
      token_hash: tokenHash,
      type: otpType,
    });
    if (error) {
      return NextResponse.redirect(new URL("/login?error=link_invalid", origin));
    }
    if (otpType === "recovery") {
      return NextResponse.redirect(new URL("/reset-password", origin));
    }
    if (data.user) {
      await ensureProfileAndPolicies(supabase, data.user);
      if (data.session) {
        return NextResponse.redirect(new URL(nextPath, origin));
      }
    }
    return NextResponse.redirect(new URL("/login?confirmed=1", origin));
  }

  return NextResponse.redirect(new URL("/login?error=link_invalid", origin));
}
