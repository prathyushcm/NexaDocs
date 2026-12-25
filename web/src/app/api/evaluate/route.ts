import { NextResponse, type NextRequest } from "next/server";
import { z } from "zod";
import { requireApiUser } from "@/lib/auth/server";
import { UUID_RE } from "@/lib/auth/validation";
import { classifyDbError, logSafePgError } from "@/lib/db/errors";
import {
  EmbeddingServiceError,
  formatPgVectorLiteral,
  isEmbeddingServiceConfigured,
  RemoteFastApiEmbeddingProvider,
} from "@/lib/embeddings/service-client";
import {
  DEFAULT_EVALUATION_QUESTIONS,
  type EvaluationQuestion,
} from "@/lib/evaluation/dataset";
import {
  scoreEvaluationQuestion,
  summarizeEvaluation,
  type EvaluationMode,
  type QuestionEvalResult,
} from "@/lib/evaluation/evaluator";
import {
  DEFAULT_FREE_TIER_MODEL,
  GeminiClientError,
  generateGeminiAnswer,
  isGeminiConfigured,
} from "@/lib/llm/gemini";
import {
  buildRagPrompt,
  SYSTEM_PROMPT,
  type RetrievedChunkItem,
} from "@/lib/llm/prompt-templates";
import { verifySameOrigin } from "@/lib/security/origin";
import { checkRateLimit } from "@/lib/security/rate-limit";

export const maxDuration = 60;

const customQuestionSchema = z.object({
  question: z.string().trim().min(3, "Each question must be at least 3 characters.").max(500),
  expected_answer: z.string().trim().max(1000).optional().default(""),
  expected_source: z.string().trim().max(255).optional().default(""),
  key_terms: z.array(z.string().trim().min(1).max(80)).max(20).optional().default([]),
  category: z.enum(["factual", "conceptual", "negative"]).default("factual"),
});

const runSchema = z.object({
  topK: z.number().int().min(1).max(12).default(4),
  mode: z
    .enum(["default_ai_ml_12", "custom_ground_truth", "retrieval_check"])
    .default("default_ai_ml_12"),
  documentId: z.string().regex(UUID_RE).nullable().optional(),
  questions: z.array(customQuestionSchema).min(1).max(20).optional(),
});

export async function GET() {
  const auth = await requireApiUser();
  if (!auth.ok) return auth.response;

  const [runsRes, docsRes, embRes, jobsRes] = await Promise.all([
    auth.supabase
      .from("evaluation_runs")
      .select("id, top_k, model_name, summary_json, results_json, created_at")
      .eq("user_id", auth.user.id)
      .order("created_at", { ascending: false })
      .limit(20),
    auth.supabase
      .from("documents")
      .select("id, file_name, file_type, status, num_pages, num_chunks, error_message, updated_at")
      .eq("user_id", auth.user.id)
      .order("updated_at", { ascending: false })
      .limit(50),
    auth.supabase
      .from("document_embeddings")
      .select("document_id")
      .eq("user_id", auth.user.id)
      .limit(5000),
    auth.supabase
      .from("document_processing_jobs")
      .select("document_id, stage, progress, error_summary, updated_at")
      .eq("user_id", auth.user.id)
      .order("updated_at", { ascending: false })
      .limit(200),
  ]);

  if (runsRes.error) {
    logSafePgError("evaluation_runs.list", runsRes.error);
    return NextResponse.json(
      { error: classifyDbError(runsRes.error, "load evaluation runs") },
      { status: 500 },
    );
  }
  if (docsRes.error) {
    logSafePgError("evaluate.documents.list", docsRes.error);
  }

  const embCountByDoc = new Map<string, number>();
  for (const row of embRes.data ?? []) {
    const id = String(row.document_id ?? "");
    if (id) embCountByDoc.set(id, (embCountByDoc.get(id) ?? 0) + 1);
  }

  const latestJobByDoc = new Map<
    string,
    { stage: string; progress: number; errorSummary: string | null }
  >();
  for (const row of jobsRes.data ?? []) {
    const id = String(row.document_id ?? "");
    if (id && !latestJobByDoc.has(id)) {
      latestJobByDoc.set(id, {
        stage: String(row.stage ?? ""),
        progress: Number(row.progress ?? 0),
        errorSummary: row.error_summary ? String(row.error_summary) : null,
      });
    }
  }

  const documents = (docsRes.data ?? []).map((d) => {
    const id = String(d.id);
    const status = String(d.status ?? "uploaded");
    const numChunks = Number(d.num_chunks ?? 0);
    const embeddingCount = embCountByDoc.get(id) ?? 0;
    const job = latestJobByDoc.get(id) ?? null;
    return {
      id,
      fileName: String(d.file_name ?? ""),
      fileType: String(d.file_type ?? "").toLowerCase(),
      status,
      numPages: Number(d.num_pages ?? 0),
      numChunks,
      embeddingCount,
      latestJobStage: job?.stage ?? null,
      latestJobError: job?.errorSummary ?? null,
      errorMessage: d.error_message ? String(d.error_message) : null,
      eligibleForEvaluation: status === "ready" && numChunks > 0 && embeddingCount > 0,
      updatedAt: String(d.updated_at ?? ""),
    };
  });

  return NextResponse.json({
    dataset: DEFAULT_EVALUATION_QUESTIONS,
    runs: runsRes.data ?? [],
    documents,
    prerequisites: {
      embeddingServiceConfigured: isEmbeddingServiceConfigured(),
      geminiConfigured: isGeminiConfigured(),
      readyDocumentCount: documents.filter((d) => d.eligibleForEvaluation).length,
    },
  });
}

export async function POST(request: NextRequest) {
  const originError = verifySameOrigin(request);
  if (originError) return originError;

  const auth = await requireApiUser();
  if (!auth.ok) return auth.response;

  const limit = checkRateLimit(`evaluate:${auth.user.id}`, 5, 60_000);
  if (!limit.allowed) {
    return NextResponse.json(
      { error: "Evaluation rate limit reached. Please wait a minute before re-running." },
      { status: 429, headers: { "Retry-After": String(limit.retryAfterSeconds) } },
    );
  }

  const raw = await request.json().catch(() => ({}));
  const parsed = runSchema.safeParse(raw);
  if (!parsed.success) {
    return NextResponse.json(
      { error: parsed.error.issues[0]?.message ?? "Invalid evaluation request." },
      { status: 400 },
    );
  }

  const { topK, mode, documentId } = parsed.data;
  const wantLlm = mode !== "retrieval_check";

  if (!isEmbeddingServiceConfigured()) {
    return NextResponse.json(
      {
        error:
          "Embedding service is not configured. Start services/embedding_service/ or set real EMBEDDING_SERVICE_URL and EMBEDDING_SERVICE_SECRET in web/.env.local before running evaluation.",
      },
      { status: 503 },
    );
  }

  if (wantLlm && !isGeminiConfigured()) {
    return NextResponse.json(
      {
        error:
          "GEMINI_API_KEY is missing or still a placeholder. Configure a real Google AI Studio free-tier key or switch to Retrieval Check Only mode.",
      },
      { status: 503 },
    );
  }

  // Resolve target document(s) strictly within authenticated user's workspace
  let selectedDocName: string | null = null;
  let filterDocumentIds: string[] | null = null;

  if (documentId) {
    const { data: doc, error: docErr } = await auth.supabase
      .from("documents")
      .select("id, user_id, file_name, status, num_chunks")
      .eq("id", documentId)
      .eq("user_id", auth.user.id)
      .maybeSingle();

    if (docErr || !doc || doc.user_id !== auth.user.id) {
      return NextResponse.json(
        { error: "Selected document was not found in your account." },
        { status: 404 },
      );
    }
    if (doc.status !== "ready" || Number(doc.num_chunks ?? 0) <= 0) {
      return NextResponse.json(
        {
          error: `'${String(doc.file_name)}' is not fully indexed yet (status: ${String(doc.status)}, chunks: ${Number(doc.num_chunks ?? 0)}).`,
        },
        { status: 400 },
      );
    }
    selectedDocName = String(doc.file_name);
    filterDocumentIds = [documentId];
  } else {
    const { count: readyCount } = await auth.supabase
      .from("documents")
      .select("id", { count: "exact", head: true })
      .eq("user_id", auth.user.id)
      .eq("status", "ready");

    if (!readyCount || readyCount <= 0) {
      return NextResponse.json(
        {
          error:
            "No indexed documents are ready yet. Upload and index a document (or finish indexing an existing one) before running evaluation.",
        },
        { status: 400 },
      );
    }
  }

  let evalItems: EvaluationQuestion[];
  let datasetLabel: string;

  if (mode === "default_ai_ml_12") {
    evalItems = DEFAULT_EVALUATION_QUESTIONS.map((q) => ({
      ...q,
      expected_source:
        selectedDocName && q.category !== "negative"
          ? selectedDocName
          : q.expected_source,
    }));
    datasetLabel = "Built-in AI/ML Benchmark (12 Qs)";
  } else {
    const custom = parsed.data.questions ?? [];
    if (custom.length === 0) {
      return NextResponse.json(
        { error: "Add at least one evaluation question before running." },
        { status: 400 },
      );
    }
    if (mode === "custom_ground_truth") {
      const missingRef = custom.find(
        (q) => q.category !== "negative" && !q.expected_answer.trim(),
      );
      if (missingRef) {
        return NextResponse.json(
          {
            error:
              "Every in-scope ground-truth question requires an Expected Answer (or use Retrieval Check Only mode).",
          },
          { status: 400 },
        );
      }
    }
    evalItems = custom.map((q, idx) => ({
      question_id: `C${String(idx + 1).padStart(2, "0")}`,
      question: q.question,
      expected_answer: q.expected_answer,
      expected_source:
        q.category === "negative"
          ? ""
          : q.expected_source || selectedDocName || "",
      key_terms:
        q.key_terms.length > 0
          ? q.key_terms
          : q.expected_answer
              .toLowerCase()
              .split(/\W+/)
              .filter((w) => w.length > 4)
              .slice(0, 6),
      category: q.category,
    }));
    datasetLabel =
      mode === "retrieval_check"
        ? `Retrieval Check (${evalItems.length} Qs)`
        : `Custom Ground-Truth (${evalItems.length} Qs)`;
  }

  const embedder = new RemoteFastApiEmbeddingProvider();
  const results: QuestionEvalResult[] = [];
  let activeModel = wantLlm ? DEFAULT_FREE_TIER_MODEL : "retrieval-only";

  try {
    for (const item of evalItems) {
      const qVec = await embedder.embedQuery(item.question);
      const vecLiteral = formatPgVectorLiteral(qVec);

      const { data: rows, error: rpcErr } = await auth.supabase.rpc(
        "match_document_chunks",
        {
          query_embedding: vecLiteral,
          match_count: topK,
          min_similarity: 0.0,
          expected_model: embedder.metadata.modelName,
          filter_document_ids: filterDocumentIds,
        },
      );

      if (rpcErr) {
        logSafePgError("evaluate.match_document_chunks", rpcErr);
        return NextResponse.json(
          { error: classifyDbError(rpcErr, "query vector store during evaluation") },
          { status: 500 },
        );
      }

      const chunks: RetrievedChunkItem[] = (
        (rows as Record<string, unknown>[] | null) ?? []
      )
        .filter((r) => Boolean(r.content))
        .map((r, idx) => ({
          rank: idx + 1,
          chunkId: String(r.chunk_id ?? ""),
          chunkCode: String(r.chunk_code ?? ""),
          chunkIndex: Number(r.chunk_index ?? idx),
          documentId: String(r.document_id ?? ""),
          documentName: String(r.document_name ?? "Document"),
          fileType: String(r.file_type ?? ""),
          pageNumber:
            r.page_number !== null && r.page_number !== undefined
              ? Number(r.page_number)
              : null,
          sourceLocation: String(r.source_location ?? r.document_name ?? ""),
          text: String(r.content ?? ""),
          score: Number(r.similarity ?? 0),
        }));

      let answer = "";
      let llmAvailable = false;
      if (wantLlm && chunks.length > 0) {
        try {
          const gem = await generateGeminiAnswer(
            buildRagPrompt(item.question, chunks),
            SYSTEM_PROMPT,
          );
          answer = gem.text;
          activeModel = gem.model;
          llmAvailable = true;
        } catch (gemErr) {
          answer =
            gemErr instanceof GeminiClientError
              ? gemErr.message
              : "LLM unavailable during evaluation.";
          llmAvailable = false;
        }
      } else if (wantLlm && chunks.length === 0) {
        answer = "I could not find this information in the provided documents.";
        llmAvailable = true;
      }

      results.push(
        scoreEvaluationQuestion(item, {
          retrievedSources: chunks.map((c) => c.documentName),
          topSimilarityScore: chunks[0]?.score ?? 0,
          combinedContext: chunks.map((c) => c.text).join(" "),
          answer,
          llmAvailable,
          hasGroundTruth: mode !== "retrieval_check",
        }),
      );
    }
  } catch (err) {
    if (err instanceof EmbeddingServiceError) {
      return NextResponse.json({ error: err.message }, { status: 503 });
    }
    return NextResponse.json(
      { error: "Evaluation could not be completed. Please try again later." },
      { status: 500 },
    );
  }

  const summary = summarizeEvaluation(results, {
    mode: mode as EvaluationMode,
    documentId: documentId ?? null,
    documentName: selectedDocName,
    datasetLabel,
  });

  const { data: savedRun, error: saveErr } = await auth.supabase
    .from("evaluation_runs")
    .insert({
      user_id: auth.user.id,
      top_k: topK,
      model_name: activeModel,
      summary_json: summary,
      results_json: results,
    })
    .select("id, top_k, model_name, summary_json, results_json, created_at")
    .single();

  if (saveErr) {
    logSafePgError("evaluation_runs.insert", saveErr);
  }

  return NextResponse.json({
    run: savedRun ?? {
      top_k: topK,
      model_name: activeModel,
      summary_json: summary,
      results_json: results,
      created_at: new Date().toISOString(),
    },
    persisted: !saveErr,
  });
}
