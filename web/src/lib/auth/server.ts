import type { SupabaseClient, User } from "@supabase/supabase-js";
import { cache } from "react";
import { redirect } from "next/navigation";
import { NextResponse } from "next/server";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import { isSupabaseEnvConfigured } from "@/lib/supabase/env";
import { getInitials, isValidUuid } from "./validation";

export interface AuthenticatedUserSummary {
  id: string;
  email: string;
  fullName: string;
  initials: string;
  createdAt: string;
  onboardingCompleted: boolean;
  themePreference: "dark" | "light";
  prefTopK: number;
  prefMinScore: number;
  prefChunkSize: number;
  prefChunkOverlap: number;
}

// Per-request memoization only (React `cache`); never shared across users or requests.
export const getOptionalUser = cache(
  async (): Promise<{
    supabase: SupabaseClient | null;
    user: User | null;
  }> => {
    if (!isSupabaseEnvConfigured()) {
      return { supabase: null, user: null };
    }
    const supabase = await createSupabaseServerClient();
    const {
      data: { user },
      error,
    } = await supabase.auth.getUser();
    if (error || !user || !isValidUuid(user.id)) {
      return { supabase, user: null };
    }
    return { supabase, user };
  },
);

export async function requirePageUser(nextPath = "/dashboard"): Promise<{
  supabase: SupabaseClient;
  user: User;
  profile: AuthenticatedUserSummary;
}> {
  if (!isSupabaseEnvConfigured()) {
    redirect("/login?error=env_missing");
  }
  const { supabase, user } = await getOptionalUser();
  if (!supabase || !user) {
    redirect(`/login?next=${encodeURIComponent(nextPath)}`);
  }
  const profile = await loadOrBootstrapProfile(supabase, user);
  return { supabase, user, profile };
}

export async function requireApiUser(): Promise<
  | { ok: true; supabase: SupabaseClient; user: User }
  | { ok: false; response: NextResponse }
> {
  if (!isSupabaseEnvConfigured()) {
    return {
      ok: false,
      response: NextResponse.json(
        { error: "Supabase environment variables are not configured." },
        { status: 503 },
      ),
    };
  }
  const { supabase, user } = await getOptionalUser();
  if (!supabase || !user) {
    return {
      ok: false,
      response: NextResponse.json(
        { error: "Authentication required. Please sign in again." },
        { status: 401 },
      ),
    };
  }
  return { ok: true, supabase, user };
}

/**
 * Idempotently ensures the authenticated user owns a `public.profiles` row and
 * syncs any policy acceptance metadata recorded during sign-up.
 * Uses strictly the user's own session JWT (RLS enforced).
 */
export async function ensureProfileAndPolicies(
  supabase: SupabaseClient,
  user: User,
): Promise<void> {
  if (!isValidUuid(user.id)) return;
  const email = (user.email ?? "").trim().toLowerCase();
  const meta =
    user.user_metadata && typeof user.user_metadata === "object"
      ? (user.user_metadata as Record<string, unknown>)
      : {};
  const rawName = String(meta.full_name ?? email.split("@")[0] ?? "NexaDocs User").trim();
  const safeName = rawName.length >= 2 ? rawName.slice(0, 100) : "NexaDocs User";

  try {
    const { data: existing } = await supabase
      .from("profiles")
      .select("id")
      .eq("id", user.id)
      .maybeSingle();

    if (!existing && email) {
      await supabase.from("profiles").insert({
        id: user.id,
        full_name: safeName,
        email,
      });
    }
  } catch {
    // Do not block sign-in if optional columns differ or row already exists.
  }

  try {
    const privVersion =
      typeof meta.accepted_privacy_version === "string"
        ? meta.accepted_privacy_version.trim().slice(0, 32)
        : "";
    if (!privVersion) return;

    const acceptedAt =
      typeof meta.policy_accepted_at === "string" && meta.policy_accepted_at
        ? meta.policy_accepted_at
        : new Date().toISOString();

    const rows: {
      user_id: string;
      policy_type: "privacy_policy" | "terms_of_service";
      policy_version: string;
      accepted_at: string;
    }[] = [
      {
        user_id: user.id,
        policy_type: "privacy_policy",
        policy_version: privVersion,
        accepted_at: acceptedAt,
      },
    ];
    if (meta.accepted_terms === true) {
      rows.push({
        user_id: user.id,
        policy_type: "terms_of_service",
        policy_version: privVersion,
        accepted_at: acceptedAt,
      });
    }

    await supabase
      .from("policy_acceptances")
      .upsert(rows, {
        onConflict: "user_id,policy_type,policy_version",
        ignoreDuplicates: true,
      });
  } catch {
    // Keep sign-in non-blocking; acceptance sync is best-effort under RLS.
  }
}

export async function loadOrBootstrapProfile(
  supabase: SupabaseClient,
  user: User,
): Promise<AuthenticatedUserSummary> {
  await ensureProfileAndPolicies(supabase, user);

  const envTopK = Math.max(1, Math.min(Number.parseInt(process.env.TOP_K ?? "4", 10) || 4, 12));
  const rawMinScore = Number(process.env.MIN_SIMILARITY_SCORE ?? "0.0");
  const envMinScore =
    Number.isFinite(rawMinScore) && rawMinScore >= 0 && rawMinScore <= 1 ? rawMinScore : 0.0;
  const envChunkSize = Math.max(
    200,
    Math.min(Number.parseInt(process.env.CHUNK_SIZE ?? "650", 10) || 650, 2000),
  );
  const rawOverlap = Number.parseInt(process.env.CHUNK_OVERLAP ?? "120", 10);
  const envChunkOverlap =
    Number.isFinite(rawOverlap) && rawOverlap >= 0 && rawOverlap < envChunkSize
      ? rawOverlap
      : Math.min(120, envChunkSize - 1);

  const meta =
    user.user_metadata && typeof user.user_metadata === "object"
      ? (user.user_metadata as Record<string, unknown>)
      : {};
  const fallbackEmail = (user.email ?? "").trim();
  const fallbackName = String(
    meta.full_name ?? fallbackEmail.split("@")[0] ?? "NexaDocs User",
  ).trim();

  try {
    const { data } = await supabase
      .from("profiles")
      .select(
        "full_name, email, created_at, onboarding_completed, theme_preference, pref_top_k, pref_min_score, pref_chunk_size, pref_chunk_overlap",
      )
      .eq("id", user.id)
      .maybeSingle();

    const fullName = String(data?.full_name ?? fallbackName);
    const email = String(data?.email ?? fallbackEmail);
    return {
      id: user.id,
      email,
      fullName,
      initials: getInitials(fullName, email),
      createdAt: String(data?.created_at ?? user.created_at ?? ""),
      onboardingCompleted: Boolean(data?.onboarding_completed ?? false),
      themePreference: data?.theme_preference === "light" ? "light" : "dark",
      prefTopK: Number(data?.pref_top_k ?? envTopK),
      prefMinScore: Number(data?.pref_min_score ?? envMinScore),
      prefChunkSize: Number(data?.pref_chunk_size ?? envChunkSize),
      prefChunkOverlap: Number(data?.pref_chunk_overlap ?? envChunkOverlap),
    };
  } catch {
    return {
      id: user.id,
      email: fallbackEmail,
      fullName: fallbackName,
      initials: getInitials(fallbackName, fallbackEmail),
      createdAt: String(user.created_at ?? ""),
      onboardingCompleted: false,
      themePreference: "dark",
      prefTopK: envTopK,
      prefMinScore: envMinScore,
      prefChunkSize: envChunkSize,
      prefChunkOverlap: envChunkOverlap,
    };
  }
}
