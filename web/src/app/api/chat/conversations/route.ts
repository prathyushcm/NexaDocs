import { NextResponse, type NextRequest } from "next/server";
import { z } from "zod";
import { requireApiUser } from "@/lib/auth/server";
import { classifyDbError, logSafePgError } from "@/lib/db/errors";
import { verifySameOrigin } from "@/lib/security/origin";

const createSchema = z.object({
  title: z.string().trim().min(1).max(120).optional(),
});

export async function GET() {
  const auth = await requireApiUser();
  if (!auth.ok) return auth.response;

  const { data, error } = await auth.supabase
    .from("chat_conversations")
    .select("id, title, created_at, updated_at")
    .eq("user_id", auth.user.id)
    .order("updated_at", { ascending: false })
    .limit(50);

  if (error) {
    logSafePgError("chat_conversations.list", error);
    return NextResponse.json(
      { error: classifyDbError(error, "load conversations") },
      { status: 500 },
    );
  }

  return NextResponse.json({ conversations: data ?? [] });
}

export async function POST(request: NextRequest) {
  const originError = verifySameOrigin(request);
  if (originError) return originError;

  const auth = await requireApiUser();
  if (!auth.ok) return auth.response;

  const raw = await request.json().catch(() => ({}));
  const parsed = createSchema.safeParse(raw);
  const title = parsed.success && parsed.data.title ? parsed.data.title : "New Conversation";
  const now = new Date().toISOString();

  const { data, error } = await auth.supabase
    .from("chat_conversations")
    .insert({
      user_id: auth.user.id,
      title,
      created_at: now,
      updated_at: now,
    })
    .select("id, title, created_at, updated_at")
    .single();

  if (error || !data) {
    logSafePgError("chat_conversations.insert", error);
    return NextResponse.json(
      { error: classifyDbError(error, "create conversation") },
      { status: 500 },
    );
  }

  return NextResponse.json({ conversation: data }, { status: 201 });
}
