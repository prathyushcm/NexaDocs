import { createBrowserClient } from "@supabase/ssr";
import { getPublicSupabaseConfig } from "./env";

/**
 * Browser-side Supabase client scoped strictly to the public publishable/anon key.
 * All data access remains subject to PostgreSQL Row Level Security (RLS).
 */
export function createSupabaseBrowserClient() {
  const { url, publishableKey } = getPublicSupabaseConfig();
  return createBrowserClient(url, publishableKey);
}
