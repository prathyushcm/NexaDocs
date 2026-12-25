import { NextResponse, type NextRequest } from "next/server";
import { z } from "zod";
import { loadOrBootstrapProfile, requireApiUser } from "@/lib/auth/server";
import { UUID_RE } from "@/lib/auth/validation";
import { logSafePgError } from "@/lib/db/errors";
import {
  EmbeddingServiceError,
  formatPgVectorLiteral,
  RemoteFastApiEmbeddingProvider,
} from "@/lib/embeddings/service-client";
import { GeminiClientError, streamGeminiAnswer } from "@/lib/llm/gemini";
import {
  buildRagPrompt,
  deduplicateSources,
  SYSTEM_PROMPT,
  type ConversationTurn,
  type RetrievedChunkItem,
} from "@/lib/llm/prompt-templates";
import { verifySameOrigin } from "@/lib/security/origin";
import { checkRateLimit } from "@/lib/security/rate-limit";

export const maxDuration = 60;

const chatSchema = z.object({
  question: z.string().trim().min(1, "Please enter a question.").max(2000),
  conversationId: z.string().regex(UUID_RE).optional(),
  filterDocumentIds: z.array(z.string().regex(UUID_RE)).max(50).optional(),
  topK: z.number().int().min(1).max(12).optional(),
  minScore: z.number().min(0).max(1).optional(),
});

function ndjsonLine(event: Record<string, unknown>): Uint8Array {
  return new TextEncoder().encode(`${JSON.stringify(event)}\n`);
}

export async function POST(request: NextRequest) {
  const originError = verifySameOrigin(request);
  if (originError) return originError;

  const auth = await requireApiUser();
  if (!auth.ok) return auth.response;

  const limit = checkRateLimit(`chat:${auth.user.id}`, 30, 60_000);
  if (!limit.allowed) {
    return NextResponse.json(
      { error: "Too many chat requests. Please wait a moment." },
      { status: 429, headers: { "Retry-After": String(limit.retryAfterSeconds) } },
    );
  }

  let raw: unknown;
  try {
    raw = await request.json();
  } catch {
    return NextResponse.json({ error: "Invalid JSON body." }, { status: 400 });
  }

  const parsed = chatSchema.safeParse(raw);
  if (!parsed.success) {
    return NextResponse.json(
      { error: parsed.error.issues[0]?.message ?? "Invalid chat request." },
      { status: 400 },
    );
  }

  const { question, filterDocumentIds } = parsed.data;
  const profile = await loadOrBootstrapProfile(auth.supabase, auth.user);
  const topK = Math.max(1, Math.min(parsed.data.topK ?? profile.prefTopK, 20));
  const minScore = parsed.data.minScore ?? profile.prefMinScore;

  // Ensure owned conversation exists & load bounded recent turns for follow-up context
  let convId = parsed.data.conversationId ?? "";
  let priorHistory: ConversationTurn[] = [];
  const now = new Date().toISOString();
  if (convId) {
    const { data: existingConv } = await auth.supabase
      .from("chat_conversations")
      .select("id, user_id")
      .eq("id", convId)
      .eq("user_id", auth.user.id)
      .maybeSingle();
    if (!existingConv || existingConv.user_id !== auth.user.id) {
      return NextResponse.json({ error: "Conversation not found." }, { status: 404 });
    }
    const { data: histRows } = await auth.supabase
      .from("chat_messages")
      .select("role, content")
      .eq("conversation_id", convId)
      .eq("user_id", auth.user.id)
      .order("created_at", { ascending: false })
      .limit(6);
    priorHistory = (histRows ?? [])
      .reverse()
      .filter((r) => r.role === "user" || r.role === "assistant")
      .map((r) => ({
        role: r.role as "user" | "assistant",
        content: String(r.content ?? ""),
      }));
  } else {
    const title = question.length > 60 ? `${question.slice(0, 57)}…` : question;
    const { data: createdConv, error: convErr } = await auth.supabase
      .from("chat_conversations")
      .insert({ user_id: auth.user.id, title, created_at: now, updated_at: now })
      .select("id")
      .single();
    if (convErr || !createdConv) {
      logSafePgError("chat_conversations.insert", convErr);
      return NextResponse.json(
        { error: "Could not create conversation." },
        { status: 500 },
      );
    }
    convId = String(createdConv.id);
  }

  // Persist user message first
  const { error: userMsgErr } = await auth.supabase.from("chat_messages").insert({
    user_id: auth.user.id,
    conversation_id: convId,
    role: "user",
    content: question,
    sources_json: [],
    chunks_json: [],
  });
  if (userMsgErr) {
    logSafePgError("chat_messages.insert_user", userMsgErr);
    return NextResponse.json(
      { error: "Could not save your message. Please try again." },
      { status: 500 },
    );
  }
  const { error: touchErr } = await auth.supabase
    .from("chat_conversations")
    .update({ updated_at: new Date().toISOString() })
    .eq("id", convId)
    .eq("user_id", auth.user.id);
  if (touchErr) {
    logSafePgError("chat_conversations.touch", touchErr);
  }

  // Stream response as NDJSON lines: {type: "meta"|"token"|"done"|"error", ...}
  const stream = new ReadableStream({
    async start(controller) {
      let fullAnswer = "";
      let llmError: string | null = null;
      let retrieved: RetrievedChunkItem[] = [];
      let sources: ReturnType<typeof deduplicateSources> = [];
      let closed = false;

      const safeEnqueue = (event: Record<string, unknown>) => {
        if (closed || request.signal.aborted) return;
        try {
          controller.enqueue(ndjsonLine(event));
        } catch {
          closed = true;
        }
      };

      try {
        safeEnqueue({ type: "meta", conversationId: convId });

        // 1. Embed query with exact 384-dim all-MiniLM-L6-v2
        const embedder = new RemoteFastApiEmbeddingProvider();
        const queryVec = await embedder.embedQuery(question);
        const vecLiteral = formatPgVectorLiteral(queryVec);

        // 2. Call existing RLS-enforced match_document_chunks RPC
        const rpcFilterIds =
          filterDocumentIds && filterDocumentIds.length > 0 ? filterDocumentIds : null;
        const { data: rows, error: rpcErr } = await auth.supabase.rpc(
          "match_document_chunks",
          {
            query_embedding: vecLiteral,
            match_count: topK,
            min_similarity: minScore,
            expected_model: embedder.metadata.modelName,
            filter_document_ids: rpcFilterIds,
          },
        );

        if (rpcErr) {
          logSafePgError("rpc.match_document_chunks", rpcErr);
          throw new Error("Vector similarity search failed. Please try again later.");
        }

        retrieved = ((rows as Record<string, unknown>[] | null) ?? [])
          .filter((r) => Boolean(r.content))
          .map((r, idx) => ({
            rank: idx + 1,
            chunkId: String(r.chunk_id ?? ""),
            chunkCode: String(r.chunk_code ?? ""),
            chunkIndex: Number(r.chunk_index ?? idx),
            documentId: String(r.document_id ?? ""),
            documentName: String(r.document_name ?? "Document"),
            fileType: String(r.file_type ?? ""),
            pageNumber: r.page_number !== null && r.page_number !== undefined ? Number(r.page_number) : null,
            sourceLocation: String(r.source_location ?? r.document_name ?? ""),
            text: String(r.content ?? ""),
            score: Number(r.similarity ?? 0),
          }));

        if (retrieved.length === 0) {
          fullAnswer =
            "I could not find relevant information for this question in the uploaded documents.";
          safeEnqueue({ type: "sources", sources: [], chunks: [] });
          safeEnqueue({ type: "token", text: fullAnswer });
        } else {
          sources = deduplicateSources(retrieved);
          safeEnqueue({ type: "sources", sources, chunks: retrieved });

          // 3. Stream grounded answer from Google Gemini Free Tier
          const prompt = buildRagPrompt(question, retrieved, priorHistory);
          try {
            const { stream: tokenStream } = await streamGeminiAnswer(
              prompt,
              SYSTEM_PROMPT,
            );
            for await (const piece of tokenStream) {
              if (request.signal.aborted) break;
              fullAnswer += piece;
              safeEnqueue({ type: "token", text: piece });
            }
          } catch (gemErr) {
            llmError =
              gemErr instanceof GeminiClientError
                ? gemErr.message
                : "Google Gemini is temporarily unavailable.";
            const fallbackMsg = `${llmError}\n\nRelevant document excerpts are still shown below so you can inspect the source context directly.`;
            fullAnswer = fullAnswer ? `${fullAnswer}\n\n${fallbackMsg}` : fallbackMsg;
            safeEnqueue({ type: "token", text: fallbackMsg });
          }
        }
      } catch (err) {
        llmError =
          err instanceof EmbeddingServiceError
            ? err.message
            : err instanceof Error
              ? err.message
              : "Could not complete your question right now.";
        fullAnswer = llmError;
        safeEnqueue({ type: "error", message: llmError });
      }

      // Persist assistant message
      const { error: asstErr } = await auth.supabase.from("chat_messages").insert({
        user_id: auth.user.id,
        conversation_id: convId,
        role: "assistant",
        content: fullAnswer || (request.signal.aborted ? "Generation stopped." : "No response was generated."),
        sources_json: sources,
        chunks_json: retrieved,
        llm_error: llmError,
      });
      if (asstErr) {
        logSafePgError("chat_messages.insert_assistant", asstErr);
      }

      safeEnqueue({ type: "done", conversationId: convId, llmError });
      if (!closed) {
        try {
          controller.close();
        } catch {
          // stream already closed by client abort
        }
      }
    },
  });

  return new Response(stream, {
    headers: {
      "Content-Type": "application/x-ndjson; charset=utf-8",
      "Cache-Control": "no-store",
    },
  });
}
