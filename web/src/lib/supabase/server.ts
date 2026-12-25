import { createServerClient } from "@supabase/ssr";
import { cookies } from "next/headers";
import { getPublicSupabaseConfig } from "./env";

/**
 * Per-request server-side Supabase client (Server Components, Route Handlers, Server Actions).
 *
 * Security invariants:
 * - Always creates a fresh client per request (never cached across users).
 * - Uses ONLY the public publishable/anon key + the request's user session cookies
 *   so PostgreSQL Row Level Security (`auth.uid()`) is strictly enforced.
 * - Uses `getAll` / `setAll` cookie methods as required by `@supabase/ssr`.
 */
export async function createSupabaseServerClient() {
  const cookieStore = await cookies();
  const { url, publishableKey } = getPublicSupabaseConfig();

  return createServerClient(url, publishableKey, {
    cookies: {
      getAll() {
        return cookieStore.getAll();
      },
      setAll(cookiesToSet) {
        try {
          cookiesToSet.forEach(({ name, value, options }) => {
            cookieStore.set(name, value, options);
          });
        } catch {
          // Calling `set` from a Server Component is read-only; session cookie
          // refreshes are persisted by `src/proxy.ts`.
        }
      },
    },
  });
}
