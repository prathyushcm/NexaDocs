import { NextResponse, type NextRequest } from "next/server";
import { requireApiUser } from "@/lib/auth/server";
import { isValidUuid } from "@/lib/auth/validation";
import { classifyDbError, logSafePgError } from "@/lib/db/errors";
import { verifySameOrigin } from "@/lib/security/origin";

export async function GET(
  _request: NextRequest,
  context: { params: Promise<{ id: string }> },
) {
  const auth = await requireApiUser();
  if (!auth.ok) return auth.response;

  const { id } = await context.params;
  if (!isValidUuid(id)) {
    return NextResponse.json({ error: "Invalid conversation ID." }, { status: 400 });
  }

  const { data: conv, error: convErr } = await auth.supabase
    .from("chat_conversations")
    .select("id, user_id, title, created_at, updated_at")
    .eq("id", id)
    .eq("user_id", auth.user.id)
    .maybeSingle();

  if (convErr || !conv || conv.user_id !== auth.user.id) {
    return NextResponse.json({ error: "Conversation not found." }, { status: 404 });
  }

  const { data: messages, error: msgErr } = await auth.supabase
    .from("chat_messages")
    .select("id, role, content, sources_json, chunks_json, llm_error, created_at")
    .eq("conversation_id", id)
    .eq("user_id", auth.user.id)
    .order("created_at", { ascending: true })
    .limit(200);

  if (msgErr) {
    logSafePgError("chat_messages.list", msgErr);
    return NextResponse.json(
      { error: classifyDbError(msgErr, "load chat messages") },
      { status: 500 },
    );
  }

  return NextResponse.json({ conversation: conv, messages: messages ?? [] });
}

export async function DELETE(
  request: NextRequest,
  context: { params: Promise<{ id: string }> },
) {
  const originError = verifySameOrigin(request);
  if (originError) return originError;

  const auth = await requireApiUser();
  if (!auth.ok) return auth.response;

  const { id } = await context.params;
  if (!isValidUuid(id)) {
    return NextResponse.json({ error: "Invalid conversation ID." }, { status: 400 });
  }

  const { data: deletedRows, error } = await auth.supabase
    .from("chat_conversations")
    .delete()
    .eq("id", id)
    .eq("user_id", auth.user.id)
    .select("id");

  if (error) {
    logSafePgError("chat_conversations.delete", error);
    return NextResponse.json(
      { error: classifyDbError(error, "delete conversation") },
      { status: 500 },
    );
  }
  if (!deletedRows || deletedRows.length === 0) {
    return NextResponse.json({ error: "Conversation not found." }, { status: 404 });
  }

  return NextResponse.json({ deleted: true, id });
}
