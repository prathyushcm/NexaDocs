import { NextResponse, type NextRequest } from "next/server";
import { z } from "zod";
import { requireApiUser } from "@/lib/auth/server";
import { PRIVACY_POLICY_VERSION } from "@/lib/auth/validation";
import { classifyDbError, logSafePgError } from "@/lib/db/errors";
import { verifySameOrigin } from "@/lib/security/origin";

const acceptSchema = z.object({
  policy_type: z.enum(["privacy_policy", "terms_of_service"]),
  policy_version: z.string().trim().min(1).max(32).default(PRIVACY_POLICY_VERSION),
  confirmed: z.literal(true),
});

/**
 * Records explicit user consent for a specific policy version in `public.policy_acceptances`.
 * Never overwrites existing acceptance timestamps (`ignoreDuplicates: true`).
 */
export async function POST(request: NextRequest) {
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

  const parsed = acceptSchema.safeParse(raw);
  if (!parsed.success) {
    return NextResponse.json(
      { error: "Explicit confirmation checkbox and valid policy type are required." },
      { status: 400 },
    );
  }

  const { policy_type, policy_version } = parsed.data;
  if (policy_version !== PRIVACY_POLICY_VERSION) {
    return NextResponse.json(
      { error: `Only the active policy version (v${PRIVACY_POLICY_VERSION}) can be accepted.` },
      { status: 400 },
    );
  }

  // Check if already accepted to preserve original timestamp cleanly
  const { data: existing, error: selErr } = await auth.supabase
    .from("policy_acceptances")
    .select("policy_type, policy_version, accepted_at")
    .eq("user_id", auth.user.id)
    .eq("policy_type", policy_type)
    .eq("policy_version", policy_version)
    .maybeSingle();

  if (selErr) {
    logSafePgError("policy_acceptances.check_existing", selErr);
    return NextResponse.json(
      { error: classifyDbError(selErr, "verify policy acceptance") },
      { status: 500 },
    );
  }

  if (existing) {
    return NextResponse.json({ alreadyAccepted: true, acceptance: existing });
  }

  const acceptedAt = new Date().toISOString();
  const { error: insErr } = await auth.supabase.from("policy_acceptances").insert({
    user_id: auth.user.id,
    policy_type,
    policy_version,
    accepted_at: acceptedAt,
  });

  if (insErr) {
    // Handle concurrent duplicate gracefully without overwriting original record
    if (String((insErr as { code?: string }).code ?? "") === "23505") {
      const { data: latest } = await auth.supabase
        .from("policy_acceptances")
        .select("policy_type, policy_version, accepted_at")
        .eq("user_id", auth.user.id)
        .eq("policy_type", policy_type)
        .eq("policy_version", policy_version)
        .maybeSingle();
      if (latest) {
        return NextResponse.json({ alreadyAccepted: true, acceptance: latest });
      }
    }
    logSafePgError("policy_acceptances.insert", insErr);
    return NextResponse.json(
      { error: classifyDbError(insErr, "record policy acceptance") },
      { status: 500 },
    );
  }

  return NextResponse.json(
    {
      alreadyAccepted: false,
      acceptance: { policy_type, policy_version, accepted_at: acceptedAt },
    },
    { status: 201 },
  );
}
