import { NextResponse, type NextRequest } from "next/server";
import { z } from "zod";
import { loadOrBootstrapProfile, requireApiUser } from "@/lib/auth/server";
import {
  preferencesUpdateSchema,
  profileUpdateSchema,
} from "@/lib/auth/validation";
import { classifyDbError, logSafePgError } from "@/lib/db/errors";
import { verifySameOrigin } from "@/lib/security/origin";

const patchBodySchema = z.union([
  z.object({ kind: z.literal("profile") }).merge(profileUpdateSchema),
  z.object({ kind: z.literal("preferences") }).merge(preferencesUpdateSchema),
  z.object({
    kind: z.literal("theme"),
    theme_preference: z.enum(["dark", "light"]),
  }),
  z.object({
    kind: z.literal("onboarding"),
    onboarding_completed: z.boolean(),
  }),
]);

export async function GET() {
  const auth = await requireApiUser();
  if (!auth.ok) return auth.response;

  const profile = await loadOrBootstrapProfile(auth.supabase, auth.user);
  const { data: acceptances, error } = await auth.supabase
    .from("policy_acceptances")
    .select("policy_type, policy_version, accepted_at")
    .eq("user_id", auth.user.id)
    .order("accepted_at", { ascending: false })
    .limit(20);

  if (error) {
    logSafePgError("policy_acceptances.select", error);
  }

  return NextResponse.json({
    profile,
    policyAcceptances: acceptances ?? [],
  });
}

export async function PATCH(request: NextRequest) {
  const originError = verifySameOrigin(request);
  if (originError) return originError;

  const auth = await requireApiUser();
  if (!auth.ok) return auth.response;

  let raw: unknown;
  try {
    raw = await request.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON body." }, { status: 400 });
  }

  const parsed = patchBodySchema.safeParse(raw);
  if (!parsed.success) {
    return NextResponse.json(
      { error: parsed.error.issues[0]?.message ?? "Invalid profile payload." },
      { status: 400 },
    );
  }

  const payload = parsed.data;
  const now = new Date().toISOString();
  let updateFields: Record<string, unknown>;

  if (payload.kind === "profile") {
    updateFields = { full_name: payload.full_name, updated_at: now };
  } else if (payload.kind === "preferences") {
    updateFields = {
      pref_top_k: payload.pref_top_k,
      pref_min_score: payload.pref_min_score,
      pref_chunk_size: payload.pref_chunk_size,
      pref_chunk_overlap: payload.pref_chunk_overlap,
      updated_at: now,
    };
  } else if (payload.kind === "theme") {
    updateFields = { theme_preference: payload.theme_preference, updated_at: now };
  } else {
    updateFields = { onboarding_completed: payload.onboarding_completed, updated_at: now };
  }

  const { error } = await auth.supabase
    .from("profiles")
    .update(updateFields)
    .eq("id", auth.user.id);

  if (error) {
    logSafePgError("profiles.update", error);
    return NextResponse.json(
      { error: classifyDbError(error, "update your profile") },
      { status: 500 },
    );
  }

  const profile = await loadOrBootstrapProfile(auth.supabase, auth.user);
  return NextResponse.json({ profile });
}
