/**
 * Exact TypeScript port of Python `src/evaluation/evaluator.py` scoring metrics,
 * extended with real binary classification metrics (Precision, Recall, F1, Accuracy,
 * and 2x2 Confusion Matrix) derived strictly from actual evaluation outcomes.
 *
 * Honesty guarantees:
 * - Never fabricates percentages or labels.
 * - Returns `null` for classification metrics when ground-truth labels or LLM
 *   answers are unavailable (e.g., retrieval-only testing).
 */

import type { EvaluationQuestion } from "./dataset.ts";

export type EvaluationMode =
  | "default_ai_ml_12"
  | "custom_ground_truth"
  | "retrieval_check";

const STOPWORDS = new Set([
  "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have",
  "in", "is", "it", "of", "on", "or", "that", "the", "this", "to", "was", "were",
  "with", "what", "why", "how", "when", "where", "which", "who", "does", "do",
  "can", "will", "not", "their", "they", "them", "its", "into", "than", "then",
]);

const REFUSAL_PHRASES = [
  "not available",
  "could not find",
  "not found",
  "not mentioned",
  "does not contain",
  "cannot be found",
  "no information",
];

export function isRefusalAnswer(answer: string): boolean {
  const lower = (answer ?? "").toLowerCase();
  return REFUSAL_PHRASES.some((p) => lower.includes(p));
}

export function tokenizeContent(text: string): string[] {
  const words = (text ?? "").toLowerCase().match(/[a-z0-9]+/g) ?? [];
  return words.filter((w) => w.length > 2 && !STOPWORDS.has(w));
}

export function computeTokenF1(prediction: string, reference: string): number {
  const pred = new Set(tokenizeContent(prediction));
  const ref = new Set(tokenizeContent(reference));
  if (pred.size === 0 || ref.size === 0) return 0;
  let overlap = 0;
  for (const tok of pred) {
    if (ref.has(tok)) overlap += 1;
  }
  if (overlap === 0) return 0;
  const precision = overlap / pred.size;
  const recall = overlap / ref.size;
  return (2 * precision * recall) / (precision + recall);
}

export function computeKeywordCoverage(text: string, keyTerms: readonly string[]): number {
  if (keyTerms.length === 0) return 1;
  const lower = (text ?? "").toLowerCase();
  const hits = keyTerms.filter((t) => lower.includes(t.toLowerCase())).length;
  return hits / keyTerms.length;
}

export function computeGroundingOverlap(answer: string, contextText: string): number {
  const ans = new Set(tokenizeContent(answer));
  const ctx = new Set(tokenizeContent(contextText));
  if (ans.size === 0 || ctx.size === 0) return 0;
  let overlap = 0;
  for (const tok of ans) {
    if (ctx.has(tok)) overlap += 1;
  }
  return overlap / ans.size;
}

export interface ConfusionMatrixCounts {
  tp: number;
  fp: number;
  fn: number;
  tn: number;
}

export interface QuestionEvalResult {
  question_id: string;
  category: "factual" | "conceptual" | "negative";
  question: string;
  expected_answer: string;
  actual_answer: string;
  expected_source: string;
  retrieved_sources: string[];
  top_similarity_score: number;
  retrieval_hit: boolean | null;
  keyword_coverage: number | null;
  token_f1: number | null;
  grounding_score: number | null;
  llm_available: boolean;
  evaluation_result: "Pass" | "Partial" | "Fail" | "Retrieval Only";
  confusion_bucket?: "TP" | "FP" | "FN" | "TN" | null;
  notes: string;
}

export interface EvaluationSummary {
  total_questions: number;
  retrieval_evaluated: number;
  retrieval_hits: number;
  retrieval_hit_rate: number;
  llm_evaluated: number;
  avg_keyword_coverage: number | null;
  avg_token_f1: number | null;
  avg_grounding_score: number | null;
  precision: number | null;
  recall: number | null;
  f1_score: number | null;
  accuracy: number | null;
  confusion_matrix: ConfusionMatrixCounts | null;
  status_counts: Record<string, number>;
  mode?: EvaluationMode;
  document_id?: string | null;
  document_name?: string | null;
  dataset_label?: string | null;
}

export function scoreEvaluationQuestion(
  item: EvaluationQuestion,
  params: {
    retrievedSources: string[];
    topSimilarityScore: number;
    combinedContext: string;
    answer: string;
    llmAvailable: boolean;
    hasGroundTruth?: boolean;
  },
): QuestionEvalResult {
  const hasGroundTruth = params.hasGroundTruth !== false;
  const retrievalHit: boolean | null =
    item.category === "negative" || !item.expected_source
      ? null
      : params.retrievedSources.some((src) =>
          src.toLowerCase().includes(item.expected_source.toLowerCase()),
        );

  let kwCov: number | null = null;
  let f1: number | null = null;
  let grounding: number | null = null;
  let label: QuestionEvalResult["evaluation_result"] = "Retrieval Only";
  let bucket: QuestionEvalResult["confusion_bucket"] = null;
  let notes = "LLM unavailable or retrieval-only mode; evaluated retrieval only.";

  if (params.llmAvailable && hasGroundTruth) {
    kwCov = Number(computeKeywordCoverage(params.answer, item.key_terms).toFixed(3));
    f1 = Number(computeTokenF1(params.answer, item.expected_answer).toFixed(3));
    grounding = Number(
      computeGroundingOverlap(params.answer, params.combinedContext).toFixed(3),
    );
    const refused = !params.answer.trim() || isRefusalAnswer(params.answer);

    if (item.category === "negative") {
      // Actual negative (out of scope): refusing is TN, answering/hallucinating is FP
      bucket = refused ? "TN" : "FP";
      label = refused ? "Pass" : "Fail";
      notes = refused
        ? "Correctly refused unsupported question."
        : "Did not clearly state the answer is absent from documents.";
    } else {
      // Actual positive (in scope): grounded substantive match is TP, miss/refusal is FN
      const answeredCorrectly =
        !refused &&
        (retrievalHit === null || retrievalHit === true) &&
        (kwCov >= 0.5 || f1 >= 0.35) &&
        grounding >= 0.35;
      bucket = answeredCorrectly ? "TP" : "FN";

      if (answeredCorrectly) {
        label = "Pass";
        notes = "Expected source retrieved and answer grounded with key concepts.";
      } else if (!refused && (retrievalHit || kwCov >= 0.33 || f1 >= 0.25)) {
        label = "Partial";
        notes = "Partially retrieved or covered some expected concepts.";
      } else {
        label = "Fail";
        notes = "Missed expected source, refused in-scope question, or missed key concepts.";
      }
    }
  }

  return {
    question_id: item.question_id,
    category: item.category,
    question: item.question,
    expected_answer: item.expected_answer,
    actual_answer: params.answer,
    expected_source: item.expected_source || "(none — out of scope)",
    retrieved_sources: params.retrievedSources,
    top_similarity_score: Number(params.topSimilarityScore.toFixed(4)),
    retrieval_hit: retrievalHit,
    keyword_coverage: kwCov,
    token_f1: f1,
    grounding_score: grounding,
    llm_available: params.llmAvailable,
    evaluation_result: label,
    confusion_bucket: bucket,
    notes,
  };
}

export function computeClassificationMetrics(
  matrix: ConfusionMatrixCounts,
): {
  precision: number | null;
  recall: number | null;
  f1_score: number | null;
  accuracy: number | null;
} {
  const total = matrix.tp + matrix.fp + matrix.fn + matrix.tn;
  const precisionDenom = matrix.tp + matrix.fp;
  const recallDenom = matrix.tp + matrix.fn;

  const precision =
    precisionDenom > 0 ? Number((matrix.tp / precisionDenom).toFixed(3)) : null;
  const recall =
    recallDenom > 0 ? Number((matrix.tp / recallDenom).toFixed(3)) : null;
  const f1_score =
    precision !== null && recall !== null && precision + recall > 0
      ? Number(((2 * precision * recall) / (precision + recall)).toFixed(3))
      : null;
  const accuracy =
    total > 0 ? Number(((matrix.tp + matrix.tn) / total).toFixed(3)) : null;

  return { precision, recall, f1_score, accuracy };
}

export function summarizeEvaluation(
  results: readonly QuestionEvalResult[],
  meta?: {
    mode?: EvaluationMode;
    documentId?: string | null;
    documentName?: string | null;
    datasetLabel?: string | null;
  },
): EvaluationSummary {
  const retrievalItems = results.filter((r) => r.retrieval_hit !== null);
  const retrievalHits = retrievalItems.filter((r) => r.retrieval_hit).length;
  const llmItems = results.filter((r) => r.llm_available && r.keyword_coverage !== null);

  const avg = (vals: number[]): number | null =>
    vals.length === 0
      ? null
      : Number((vals.reduce((a, b) => a + b, 0) / vals.length).toFixed(3));

  const statusCounts: Record<string, number> = {
    Pass: 0,
    Partial: 0,
    Fail: 0,
    "Retrieval Only": 0,
  };

  const matrix: ConfusionMatrixCounts = { tp: 0, fp: 0, fn: 0, tn: 0 };
  let classifiedCount = 0;

  for (const r of results) {
    statusCounts[r.evaluation_result] = (statusCounts[r.evaluation_result] ?? 0) + 1;
    if (r.confusion_bucket === "TP") {
      matrix.tp += 1;
      classifiedCount += 1;
    } else if (r.confusion_bucket === "FP") {
      matrix.fp += 1;
      classifiedCount += 1;
    } else if (r.confusion_bucket === "FN") {
      matrix.fn += 1;
      classifiedCount += 1;
    } else if (r.confusion_bucket === "TN") {
      matrix.tn += 1;
      classifiedCount += 1;
    }
  }

  const cls =
    classifiedCount > 0
      ? computeClassificationMetrics(matrix)
      : { precision: null, recall: null, f1_score: null, accuracy: null };

  return {
    total_questions: results.length,
    retrieval_evaluated: retrievalItems.length,
    retrieval_hits: retrievalHits,
    retrieval_hit_rate:
      retrievalItems.length > 0
        ? Number((retrievalHits / retrievalItems.length).toFixed(3))
        : 0,
    llm_evaluated: llmItems.length,
    avg_keyword_coverage: avg(llmItems.map((r) => r.keyword_coverage ?? 0)),
    avg_token_f1: avg(llmItems.map((r) => r.token_f1 ?? 0)),
    avg_grounding_score: avg(llmItems.map((r) => r.grounding_score ?? 0)),
    precision: cls.precision,
    recall: cls.recall,
    f1_score: cls.f1_score,
    accuracy: cls.accuracy,
    confusion_matrix: classifiedCount > 0 ? matrix : null,
    status_counts: statusCounts,
    mode: meta?.mode,
    document_id: meta?.documentId ?? null,
    document_name: meta?.documentName ?? null,
    dataset_label: meta?.datasetLabel ?? null,
  };
}
