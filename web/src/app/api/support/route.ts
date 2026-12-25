import { randomBytes } from "node:crypto";
import { NextResponse, type NextRequest } from "next/server";
import { z } from "zod";
import { getOptionalUser } from "@/lib/auth/server";
import { EMAIL_RE } from "@/lib/auth/validation";
import { classifyDbError, logSafePgError } from "@/lib/db/errors";
import {
  getSupportEmailAvailability,
  sendSupportEmail,
} from "@/lib/email/support-email";
import { verifySameOrigin } from "@/lib/security/origin";
import { checkRateLimit } from "@/lib/security/rate-limit";
import { isSupabaseEnvConfigured } from "@/lib/supabase/env";
import { createSupabaseServerClient } from "@/lib/supabase/server";

const ticketSchema = z.object({
  email: z.string().trim().min(5).max(254).regex(EMAIL_RE, "Please enter a valid email address."),
  subject: z.string().trim().min(3, "Subject must be 3–160 characters.").max(160),
  message: z.string().trim().min(10, "Message must be 10–4,000 characters.").max(4000),
  honeypot: z.string().optional().default(""),
});

export async function GET() {
  // Boolean availability only — NEVER exposes SUPPORT_EMAIL or SMTP credentials.
  return NextResponse.json(getSupportEmailAvailability());
}

export async function POST(request: NextRequest) {
  const originError = verifySameOrigin(request);
  if (originError) return originError;

  let raw: unknown;
  try {
    raw = await request.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON body." }, { status: 400 });
  }

  const parsed = ticketSchema.safeParse(raw);
  if (!parsed.success) {
    return NextResponse.json(
      { error: parsed.error.issues[0]?.message ?? "Invalid support request." },
      { status: 400 },
    );
  }

  // Anti-bot honeypot
  if (parsed.data.honeypot.trim().length > 0) {
    return NextResponse.json({ error: "Submission could not be processed." }, { status: 400 });
  }

  const normEmail = parsed.data.email.toLowerCase();
  const limit = checkRateLimit(`support:${normEmail}`, 5, 3_600_000);
  if (!limit.allowed) {
    return NextResponse.json(
      { error: "Too many support requests from this email. Please try again later." },
      { status: 429, headers: { "Retry-After": String(limit.retryAfterSeconds) } },
    );
  }

  if (!isSupabaseEnvConfigured()) {
    return NextResponse.json(
      { error: "Support database is not configured yet." },
      { status: 503 },
    );
  }

  const { user } = await getOptionalUser();
  const supabase = await createSupabaseServerClient();

  const dateTag = new Date().toISOString().slice(0, 10).replace(/-/g, "");
  const ticketRef = `NX-${dateTag}-${randomBytes(3).toString("hex").toUpperCase()}`;

  // Insert WITHOUT `.select()` so PostgREST uses minimal returning (no SELECT RLS required for anon!)
  const { error: dbErr } = await supabase.from("support_tickets").insert({
    ticket_ref: ticketRef,
    user_id: user ? user.id : null,
    email: normEmail,
    subject: parsed.data.subject,
    message: parsed.data.message,
    status: "open",
  });

  if (dbErr) {
    logSafePgError("support_tickets.insert", dbErr);
    return NextResponse.json(
      { error: classifyDbError(dbErr, "save your support ticket") },
      { status: 500 },
    );
  }

  const emailRes = await sendSupportEmail({
    ticketRef,
    senderEmail: normEmail,
    subject: parsed.data.subject,
    message: parsed.data.message,
  });

  return NextResponse.json(
    {
      ticketRef,
      emailStatus: emailRes.status,
      message: emailRes.userMessage,
    },
    { status: 201 },
  );
}
