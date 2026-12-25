import { NextResponse, type NextRequest } from "next/server";
import { verifySameOrigin } from "@/lib/security/origin";
import { isSupabaseEnvConfigured } from "@/lib/supabase/env";
import { createSupabaseServerClient } from "@/lib/supabase/server";

/**
 * CSRF-safe POST logout handler.
 * Validates same-origin header when present, revokes session, and clears cookies.
 */
export async function POST(request: NextRequest) {
  const originError = verifySameOrigin(request);
  if (originError) return originError;

  if (isSupabaseEnvConfigured()) {
    const supabase = await createSupabaseServerClient();
    await supabase.auth.signOut();
  }

  return NextResponse.redirect(new URL("/login", request.url), { status: 303 });
}
