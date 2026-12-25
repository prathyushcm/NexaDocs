import { createServerClient } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";
import { sanitizeRedirectPath } from "@/lib/auth/validation";
import { getPublicSupabaseConfig, isSupabaseEnvConfigured } from "./env";

const PROTECTED_PREFIXES = [
  "/dashboard",
  "/chat",
  "/documents",
  "/knowledge-base",
  "/evaluation",
  "/settings",
] as const;

const GUEST_ONLY_PATHS = new Set(["/login", "/signup"]);

function isProtectedPath(pathname: string): boolean {
  return PROTECTED_PREFIXES.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`),
  );
}

function copyCookies(source: NextResponse, target: NextResponse): NextResponse {
  for (const cookie of source.cookies.getAll()) {
    target.cookies.set(cookie);
  }
  return target;
}

/**
 * Refresh Supabase Auth session cookies on incoming requests, protect workspace
 * routes, and redirect authenticated users away from `/login` and `/signup`.
 *
 * Individual Server Components and Route Handlers MUST still verify
 * `supabase.auth.getUser()` server-side before returning or mutating user data.
 */
export async function updateSession(request: NextRequest): Promise<NextResponse> {
  if (!isSupabaseEnvConfigured()) {
    return NextResponse.next({ request });
  }

  let supabaseResponse = NextResponse.next({ request });
  const { url, publishableKey } = getPublicSupabaseConfig();

  const supabase = createServerClient(url, publishableKey, {
    cookies: {
      getAll() {
        return request.cookies.getAll();
      },
      setAll(cookiesToSet) {
        cookiesToSet.forEach(({ name, value }) => {
          request.cookies.set(name, value);
        });
        supabaseResponse = NextResponse.next({ request });
        cookiesToSet.forEach(({ name, value, options }) => {
          supabaseResponse.cookies.set(name, value, options);
        });
      },
    },
  });

  const {
    data: { user },
  } = await supabase.auth.getUser();

  const pathname = request.nextUrl.pathname;

  if (!user && isProtectedPath(pathname)) {
    const redirectUrl = request.nextUrl.clone();
    redirectUrl.pathname = "/login";
    redirectUrl.search = "";
    redirectUrl.searchParams.set("next", sanitizeRedirectPath(pathname));
    return copyCookies(supabaseResponse, NextResponse.redirect(redirectUrl));
  }

  if (user && GUEST_ONLY_PATHS.has(pathname)) {
    const redirectUrl = request.nextUrl.clone();
    redirectUrl.pathname = "/dashboard";
    redirectUrl.search = "";
    return copyCookies(supabaseResponse, NextResponse.redirect(redirectUrl));
  }

  return supabaseResponse;
}
