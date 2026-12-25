"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";
import type {
  EvaluationMode,
  EvaluationSummary,
  QuestionEvalResult,
} from "@/lib/evaluation/evaluator";
import { EmptyState } from "./EmptyState";
import {
  ConfusionMatrixCard,
  EvaluationHistoryChart,
  MetricsOverviewChart,
  PerQuestionScoresChart,
  type HistoryPoint,
} from "./EvaluationCharts";
import { Icon } from "./Icons";
import { ChartGridSkeleton, MetricGridSkeleton } from "./Skeleton";
import { StatusBadge } from "./StatusBadge";

interface EvaluationRunRow {
  id?: string;
  top_k: number;
  model_name: string;
  summary_json: EvaluationSummary;
  results_json: QuestionEvalResult[];
  created_at: string;
}

interface ExistingDocumentInfo {
  id: string;
  fileName: string;
  fileType: string;
  status: string;
  numPages: number;
  numChunks: number;
  embeddingCount: number;
  latestJobStage: string | null;
  latestJobError: string | null;
  errorMessage: string | null;
  eligibleForEvaluation: boolean;
  updatedAt: string;
}

interface Prerequisites {
  embeddingServiceConfigured: boolean;
  geminiConfigured: boolean;
  readyDocumentCount: number;
}

interface CustomQuestionDraft {
  id: string;
  question: string;
  expected_answer: string;
  key_terms_text: string;
  category: "factual" | "conceptual" | "negative";
}

function fmtPct(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return "—";
  return `${(v * 100).toFixed(1)}%`;
}

export function EvaluationView() {
  const [topK, setTopK] = useState(4);
  const [mode, setMode] = useState<EvaluationMode>("custom_ground_truth");
  const [selectedDocId, setSelectedDocId] = useState<string>("");
  const [documents, setDocuments] = useState<ExistingDocumentInfo[]>([]);
  const [prerequisites, setPrerequisites] = useState<Prerequisites | null>(null);
  const [customQuestions, setCustomQuestions] = useState<CustomQuestionDraft[]>([
    {
      id: "draft-1",
      question: "",
      expected_answer: "",
      key_terms_text: "",
      category: "factual",
    },
  ]);

  const [runs, setRuns] = useState<EvaluationRunRow[]>([]);
  const [latest, setLatest] = useState<EvaluationRunRow | null>(null);
  const [running, setRunning] = useState(false);
  const [progressMsg, setProgressMsg] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadEvaluationState = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch("/api/evaluate", { cache: "no-store" });
      if (!res.ok) {
        const d = (await res.json().catch(() => ({}))) as { error?: string };
        setError(d.error ?? "Could not load evaluation state.");
        return;
      }
      const data = (await res.json()) as {
        runs?: EvaluationRunRow[];
        documents?: ExistingDocumentInfo[];
        prerequisites?: Prerequisites;
      };
      const list = data.runs ?? [];
      setRuns(list);
      setLatest(list[0] ?? null);
      const docs = data.documents ?? [];
      setDocuments(docs);
      if (data.prerequisites) setPrerequisites(data.prerequisites);
      setSelectedDocId((prev) => {
        if (prev && docs.some((d) => d.id === prev)) return prev;
        const firstReady = docs.find((d) => d.eligibleForEvaluation);
        return firstReady ? firstReady.id : "";
      });
    } catch {
      setError("Network error while loading evaluation data.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    void fetch("/api/evaluate", { cache: "no-store" })
      .then(async (res) => {
        if (cancelled) return;
        if (!res.ok) {
          const d = (await res.json().catch(() => ({}))) as { error?: string };
          setError(d.error ?? "Could not load evaluation state.");
          return;
        }
        const data = (await res.json()) as {
          runs?: EvaluationRunRow[];
          documents?: ExistingDocumentInfo[];
          prerequisites?: Prerequisites;
        };
        if (cancelled) return;
        const list = data.runs ?? [];
        setRuns(list);
        setLatest(list[0] ?? null);
        const docs = data.documents ?? [];
        setDocuments(docs);
        if (data.prerequisites) setPrerequisites(data.prerequisites);
        const firstReady = docs.find((d) => d.eligibleForEvaluation);
        if (firstReady) setSelectedDocId(firstReady.id);
      })
      .catch(() => {
        if (!cancelled) setError("Network error while loading evaluation data.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const selectedDoc = useMemo(
    () => documents.find((d) => d.id === selectedDocId) ?? null,
    [documents, selectedDocId],
  );

  const missingBlockers = useMemo(() => {
    const issues: string[] = [];
    if (prerequisites) {
      if (prerequisites.readyDocumentCount === 0) {
        issues.push(
          "No indexed document with stored chunks and embeddings is ready yet.",
        );
      }
      if (!prerequisites.embeddingServiceConfigured) {
        issues.push(
          "Embedding service is not configured (set real EMBEDDING_SERVICE_URL and EMBEDDING_SERVICE_SECRET in web/.env.local).",
        );
      }
      if (mode !== "retrieval_check" && !prerequisites.geminiConfigured) {
        issues.push(
          "GEMINI_API_KEY is missing or still a placeholder (add a free-tier Google AI Studio key or switch to Retrieval Check Only).",
        );
      }
    }
    if (selectedDoc && !selectedDoc.eligibleForEvaluation) {
      issues.push(
        `Selected document '${selectedDoc.fileName}' is not ready for evaluation (status: ${selectedDoc.status}, chunks: ${selectedDoc.numChunks}, embeddings: ${selectedDoc.embeddingCount}).`,
      );
    }
    return issues;
  }, [prerequisites, mode, selectedDoc]);

  function addQuestionRow() {
    setCustomQuestions((prev) => [
      ...prev,
      {
        id: `draft-${Date.now()}-${prev.length}`,
        question: "",
        expected_answer: "",
        key_terms_text: "",
        category: "factual",
      },
    ]);
  }

  function removeQuestionRow(id: string) {
    setCustomQuestions((prev) => (prev.length > 1 ? prev.filter((q) => q.id !== id) : prev));
  }

  function updateQuestionRow(id: string, patch: Partial<CustomQuestionDraft>) {
    setCustomQuestions((prev) =>
      prev.map((q) => (q.id === id ? { ...q, ...patch } : q)),
    );
  }

  async function handleRun() {
    setError(null);
    setNotice(null);

    if (missingBlockers.length > 0) {
      setError(missingBlockers.join(" "));
      return;
    }

    const payloadQuestions =
      mode === "default_ai_ml_12"
        ? undefined
        : customQuestions
            .filter((q) => q.question.trim().length > 0)
            .map((q) => ({
              question: q.question.trim(),
              expected_answer: q.expected_answer.trim(),
              expected_source:
                q.category === "negative" ? "" : selectedDoc?.fileName ?? "",
              key_terms: q.key_terms_text
                .split(",")
                .map((t) => t.trim())
                .filter(Boolean),
              category: q.category,
            }));

    if (mode !== "default_ai_ml_12" && (!payloadQuestions || payloadQuestions.length === 0)) {
      setError("Enter at least one question before running evaluation.");
      return;
    }

    setRunning(true);
    setProgressMsg(
      mode === "retrieval_check"
        ? "Running retrieval query checks against Supabase pgvector…"
        : "Embedding questions, querying pgvector, and scoring Gemini responses…",
    );
    try {
      const res = await fetch("/api/evaluate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          topK,
          mode,
          documentId: selectedDocId || null,
          questions: payloadQuestions,
        }),
      });
      const data = (await res.json()) as {
        run?: EvaluationRunRow;
        persisted?: boolean;
        error?: string;
      };
      if (!res.ok || !data.run) throw new Error(data.error ?? "Evaluation failed.");
      setLatest(data.run);
      setNotice(
        data.persisted === false
          ? "Evaluation completed (results displayed below; saving run history returned a database error)."
          : "Evaluation completed and saved to your evaluation history.",
      );
      await loadEvaluationState();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not run evaluation.");
    } finally {
      setRunning(false);
      setProgressMsg("");
    }
  }

  function downloadJson() {
    if (!latest) return;
    const blob = new Blob([JSON.stringify(latest, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "evaluation_results.json";
    a.click();
    URL.revokeObjectURL(url);
  }

  const historyPoints: HistoryPoint[] = useMemo(
    () =>
      [...runs]
        .reverse()
        .map((run, idx) => ({
          label: `#${idx + 1}`,
          timestamp: String(run.created_at ?? "").slice(0, 19),
          hitRate: Number(run.summary_json?.retrieval_hit_rate ?? 0),
          grounding: run.summary_json?.avg_grounding_score ?? null,
          f1: run.summary_json?.f1_score ?? null,
          accuracy: run.summary_json?.accuracy ?? null,
        })),
    [runs],
  );

  const s = latest?.summary_json;
  const results = latest?.results_json ?? [];

  return (
    <div className="space-y-6">
      {/* Live Prerequisite Readiness */}
      <section aria-label="Evaluation prerequisites" className="grid gap-3 sm:grid-cols-3">
        <div className="nexa-card flex items-center justify-between gap-3 rounded-2xl p-4">
          <div className="min-w-0">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-subtle">
              Existing Documents
            </div>
            <div className="mt-1 truncate text-xs text-foreground">
              {loading
                ? "Checking…"
                : `${prerequisites?.readyDocumentCount ?? 0} ready / ${documents.length} total`}
            </div>
          </div>
          <StatusBadge
            label={(prerequisites?.readyDocumentCount ?? 0) > 0 ? "Ready" : "Missing"}
            tone={(prerequisites?.readyDocumentCount ?? 0) > 0 ? "gold" : "muted"}
          />
        </div>
        <div className="nexa-card flex items-center justify-between gap-3 rounded-2xl p-4">
          <div className="min-w-0">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-subtle">
              Embedding Service
            </div>
            <div className="mt-1 truncate text-xs text-foreground">
              all-MiniLM-L6-v2 · 384-dim
            </div>
          </div>
          <StatusBadge
            label={prerequisites?.embeddingServiceConfigured ? "Configured" : "Not Ready"}
            tone={prerequisites?.embeddingServiceConfigured ? "gold" : "warning"}
          />
        </div>
        <div className="nexa-card flex items-center justify-between gap-3 rounded-2xl p-4">
          <div className="min-w-0">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-subtle">
              LLM Generator
            </div>
            <div className="mt-1 truncate text-xs text-foreground">
              Google Gemini Free Tier
            </div>
          </div>
          <StatusBadge
            label={prerequisites?.geminiConfigured ? "Configured" : "Not Ready"}
            tone={prerequisites?.geminiConfigured ? "gold" : "warning"}
          />
        </div>
      </section>

      {/* Run Evaluation Configuration Card */}
      <section className="nexa-card space-y-5 rounded-2xl p-5 sm:p-6">
        <div className="grid gap-4 md:grid-cols-3">
          <div>
            <label
              htmlFor="eval-doc-select"
              className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-muted"
            >
              Target Existing Document
            </label>
            <select
              id="eval-doc-select"
              value={selectedDocId}
              onChange={(e) => setSelectedDocId(e.target.value)}
              className="h-10 w-full rounded-xl border border-border-strong bg-surface-input px-3 text-xs text-foreground focus:border-gold focus:outline-none"
            >
              <option value="">All ready documents ({prerequisites?.readyDocumentCount ?? 0})</option>
              {documents.map((doc) => (
                <option key={doc.id} value={doc.id}>
                  {doc.fileName} — {doc.numPages} pg · {doc.numChunks} ch · {doc.embeddingCount} emb ({doc.status})
                </option>
              ))}
            </select>
            {selectedDoc ? (
              <p className="mt-1.5 text-[11px] text-subtle">
                {selectedDoc.fileType.toUpperCase()} · {selectedDoc.numPages} page(s) ·{" "}
                {selectedDoc.numChunks} chunk(s) · {selectedDoc.embeddingCount} embedding(s)
                {selectedDoc.latestJobStage ? ` · stage: ${selectedDoc.latestJobStage}` : ""}
              </p>
            ) : (
              <p className="mt-1.5 text-[11px] text-subtle">
                Reuses already-uploaded documents — no re-upload needed.
              </p>
            )}
          </div>

          <div>
            <label
              htmlFor="eval-mode-select"
              className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-muted"
            >
              Evaluation Mode / Dataset
            </label>
            <select
              id="eval-mode-select"
              value={mode}
              onChange={(e) => setMode(e.target.value as EvaluationMode)}
              className="h-10 w-full rounded-xl border border-border-strong bg-surface-input px-3 text-xs text-foreground focus:border-gold focus:outline-none"
            >
              <option value="custom_ground_truth">Custom Ground-Truth Q&amp;A (P/R/F1/Acc)</option>
              <option value="retrieval_check">Retrieval Check Only (No LLM Required)</option>
              <option value="default_ai_ml_12">Built-in AI/ML Benchmark (12 Qs)</option>
            </select>
            <p className="mt-1.5 text-[11px] text-subtle">
              {mode === "retrieval_check"
                ? "Verifies chunk similarity only — never fabricates P/R/F1/Accuracy."
                : mode === "custom_ground_truth"
                  ? "Use reference answers for your selected document to compute real P/R/F1/Accuracy."
                  : "Reference dataset designed for the 6 starter AI/ML corpus files."}
            </p>
          </div>

          <div>
            <label
              htmlFor="eval-topk"
              className="mb-1.5 block text-xs font-semibold uppercase tracking-wider text-muted"
            >
              Retrieval Top-K: <span className="font-mono text-gold">{topK}</span>
            </label>
            <input
              id="eval-topk"
              type="range"
              min={1}
              max={12}
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="mt-2.5 w-full accent-[#c6a15b]"
            />
          </div>
        </div>

        {/* Inline non-destructive warning for selected unindexed doc */}
        {selectedDoc && !selectedDoc.eligibleForEvaluation ? (
          <div className="flex items-start gap-2.5 rounded-xl border border-gold/50 border-l-4 border-l-gold bg-gold-soft px-4 py-3 text-xs text-foreground">
            <Icon name="alert" size={16} className="mt-0.5 shrink-0 text-gold" />
            <span>
              <strong>{selectedDoc.fileName}</strong> is not yet ready for evaluation
              (status: <code>{selectedDoc.status}</code>, chunks: {selectedDoc.numChunks},
              embeddings: {selectedDoc.embeddingCount}). Nothing was modified automatically.
              {selectedDoc.errorMessage ? ` Reason: ${selectedDoc.errorMessage}` : ""}{" "}
              Approve and run indexing from the{" "}
              <Link href="/documents" className="font-semibold text-gold hover:underline">
                Documents page
              </Link>{" "}
              once the embedding service is running.
            </span>
          </div>
        ) : null}

        {/* Custom Question Editor */}
        {mode !== "default_ai_ml_12" ? (
          <div className="space-y-3 border-t border-border-subtle pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs font-semibold text-foreground">
                {mode === "retrieval_check"
                  ? "Probe Questions (Retrieval Only)"
                  : "Ground-Truth Reference Questions"}
              </div>
              <button
                type="button"
                onClick={addQuestionRow}
                className="nexa-btn-secondary inline-flex h-8 items-center gap-1 rounded-lg px-3 text-[11px] font-semibold"
              >
                <Icon name="plus" size={12} />
                Add Question
              </button>
            </div>

            <div className="space-y-3">
              {customQuestions.map((row, idx) => (
                <div
                  key={row.id}
                  className="grid gap-2.5 rounded-xl border border-border-subtle bg-surface-elevated/40 p-3.5 md:grid-cols-12"
                >
                  <div className="md:col-span-5">
                    <label className="mb-1 block text-[10px] font-semibold uppercase text-subtle">
                      Question #{idx + 1}
                    </label>
                    <input
                      type="text"
                      value={row.question}
                      onChange={(e) =>
                        updateQuestionRow(row.id, { question: e.target.value })
                      }
                      placeholder="Ask a specific question about the selected document…"
                      className="h-9 w-full rounded-lg border border-border-strong bg-surface-input px-3 text-xs text-foreground focus:border-gold focus:outline-none"
                    />
                  </div>
                  <div className="md:col-span-2">
                    <label className="mb-1 block text-[10px] font-semibold uppercase text-subtle">
                      Category
                    </label>
                    <select
                      value={row.category}
                      onChange={(e) =>
                        updateQuestionRow(row.id, {
                          category: e.target.value as CustomQuestionDraft["category"],
                        })
                      }
                      className="h-9 w-full rounded-lg border border-border-strong bg-surface-input px-2 text-xs text-foreground focus:border-gold focus:outline-none"
                    >
                      <option value="factual">In-scope (Factual)</option>
                      <option value="conceptual">In-scope (Conceptual)</option>
                      <option value="negative">Out-of-scope (Negative)</option>
                    </select>
                  </div>
                  {mode === "custom_ground_truth" ? (
                    <div className="md:col-span-4">
                      <label className="mb-1 block text-[10px] font-semibold uppercase text-subtle">
                        Expected Answer {row.category === "negative" ? "(optional)" : "*"}
                      </label>
                      <input
                        type="text"
                        value={row.expected_answer}
                        onChange={(e) =>
                          updateQuestionRow(row.id, { expected_answer: e.target.value })
                        }
                        placeholder={
                          row.category === "negative"
                            ? "Not available in document"
                            : "Reference answer from the document"
                        }
                        className="h-9 w-full rounded-lg border border-border-strong bg-surface-input px-3 text-xs text-foreground focus:border-gold focus:outline-none"
                      />
                    </div>
                  ) : (
                    <div className="flex items-end text-[11px] text-subtle md:col-span-4">
                      Retrieves matching chunks without calling Gemini.
                    </div>
                  )}
                  <div className="flex items-end justify-end md:col-span-1">
                    <button
                      type="button"
                      disabled={customQuestions.length === 1}
                      onClick={() => removeQuestionRow(row.id)}
                      aria-label={`Remove question ${idx + 1}`}
                      className="nexa-btn-secondary inline-flex h-9 w-9 items-center justify-center rounded-lg text-muted disabled:opacity-40"
                    >
                      <Icon name="close" size={14} />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        ) : null}

        {/* Prerequisite blockers summary */}
        {!loading && missingBlockers.length > 0 ? (
          <div
            role="status"
            className="space-y-1.5 rounded-xl border border-gold/50 border-l-4 border-l-gold bg-gold-soft px-4 py-3 text-xs text-foreground"
          >
            <div className="font-semibold">Evaluation prerequisites required:</div>
            <ul className="list-disc space-y-1 pl-4 text-muted">
              {missingBlockers.map((msg) => (
                <li key={msg}>{msg}</li>
              ))}
            </ul>
          </div>
        ) : null}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border-subtle pt-4">
          <div className="text-xs text-subtle">
            {running ? progressMsg : "Results are computed live and saved to evaluation_runs."}
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => void loadEvaluationState()}
              className="nexa-btn-secondary h-10 rounded-xl px-4 text-xs font-semibold"
            >
              Refresh
            </button>
            {latest ? (
              <button
                type="button"
                onClick={downloadJson}
                className="nexa-btn-secondary h-10 rounded-xl px-4 text-xs font-semibold"
              >
                Export JSON
              </button>
            ) : null}
            <button
              type="button"
              disabled={running || loading || missingBlockers.length > 0}
              onClick={() => void handleRun()}
              className="nexa-btn-primary inline-flex h-10 items-center justify-center rounded-xl px-5 text-xs font-semibold disabled:cursor-not-allowed disabled:opacity-60"
            >
              {running
                ? "Running Evaluation…"
                : mode === "retrieval_check"
                  ? "Run Retrieval Check"
                  : "Run Evaluation"}
            </button>
          </div>
        </div>
      </section>

      {error ? (
        <div
          role="alert"
          className="rounded-xl border border-gold/60 border-l-4 border-l-gold bg-gold-soft px-4 py-3 text-xs text-foreground"
        >
          <strong className="font-semibold">Error:</strong> {error}
        </div>
      ) : null}
      {notice ? (
        <div
          role="status"
          className="rounded-xl border border-border-strong border-l-4 border-l-gold bg-surface-elevated px-4 py-3 text-xs text-foreground"
        >
          {notice}
        </div>
      ) : null}

      {/* Metric Cards */}
      {loading ? (
        <MetricGridSkeleton count={8} />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[
            {
              label: "Precision",
              val: fmtPct(s?.precision),
              sub: s?.confusion_matrix
                ? `TP ${s.confusion_matrix.tp} / (TP+FP ${s.confusion_matrix.tp + s.confusion_matrix.fp})`
                : "Requires ground-truth run",
            },
            {
              label: "Recall",
              val: fmtPct(s?.recall),
              sub: s?.confusion_matrix
                ? `TP ${s.confusion_matrix.tp} / (TP+FN ${s.confusion_matrix.tp + s.confusion_matrix.fn})`
                : "Requires ground-truth run",
            },
            {
              label: "F1-Score",
              val: fmtPct(s?.f1_score),
              sub: "Classification F1 (P & R)",
            },
            {
              label: "Accuracy",
              val: fmtPct(s?.accuracy),
              sub: "Correct answers + refusals",
            },
            {
              label: "Retrieval Hit Rate",
              val: s && s.retrieval_evaluated > 0 ? fmtPct(s.retrieval_hit_rate) : "—",
              sub: s ? `${s.retrieval_hits}/${s.retrieval_evaluated} in-scope` : "No run yet",
            },
            {
              label: "Avg Keyword Coverage",
              val: fmtPct(s?.avg_keyword_coverage),
              sub: s ? `LLM evaluated: ${s.llm_evaluated}/${s.total_questions}` : "No run yet",
            },
            {
              label: "Avg Token F1",
              val: s && s.avg_token_f1 !== null ? s.avg_token_f1.toFixed(3) : "—",
              sub: "Answer content-word overlap",
            },
            {
              label: "Avg Grounding Score",
              val: fmtPct(s?.avg_grounding_score),
              sub: "Supported by retrieved context",
            },
          ].map((card) => (
            <div key={card.label} className="nexa-card rounded-2xl p-5">
              <div className="text-xs font-medium text-muted">{card.label}</div>
              <div className="mt-2 font-mono text-2xl font-bold text-foreground">
                {card.val}
              </div>
              <div className="mt-1 text-[11px] text-subtle">{card.sub}</div>
            </div>
          ))}
        </div>
      )}

      {/* Charts */}
      {loading ? (
        <ChartGridSkeleton />
      ) : !latest || results.length === 0 ? (
        <EmptyState
          icon="evaluation"
          title="No evaluation results yet"
          description="Select an existing document, configure prerequisites above, and run a ground-truth evaluation or retrieval check to populate real charts and history."
          action={
            <Link
              href="/documents"
              className="nexa-btn-secondary inline-flex h-9 items-center rounded-lg px-4 text-xs font-semibold"
            >
              View Documents
            </Link>
          }
        />
      ) : (
        <>
          <div className="grid gap-5 lg:grid-cols-2">
            <MetricsOverviewChart summary={latest.summary_json} />
            <ConfusionMatrixCard matrix={latest.summary_json.confusion_matrix ?? null} />
          </div>

          <div className="grid gap-5 lg:grid-cols-2">
            <PerQuestionScoresChart results={results} />
            <EvaluationHistoryChart points={historyPoints} />
          </div>

          {/* Detailed Per-Question Table */}
          <div className="nexa-card overflow-x-auto rounded-2xl">
            <table className="w-full min-w-[820px] border-collapse text-left text-xs">
              <thead>
                <tr className="border-b border-border-subtle text-[11px] font-semibold uppercase tracking-wider text-subtle">
                  <th className="px-4 py-3">ID</th>
                  <th className="px-3 py-3">Category</th>
                  <th className="px-3 py-3">Result</th>
                  <th className="px-3 py-3">Bucket</th>
                  <th className="px-3 py-3">Hit</th>
                  <th className="px-3 py-3">Top Sim</th>
                  <th className="px-3 py-3">KW Cov</th>
                  <th className="px-3 py-3">Token F1</th>
                  <th className="px-3 py-3">Grounding</th>
                  <th className="px-4 py-3">Question</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border-subtle">
                {results.map((r) => (
                  <tr key={r.question_id} className="hover:bg-surface-elevated/50">
                    <td className="px-4 py-3 font-mono font-semibold text-foreground">
                      {r.question_id}
                    </td>
                    <td className="px-3 py-3">
                      <StatusBadge label={r.category} tone="neutral" />
                    </td>
                    <td className="px-3 py-3">
                      <StatusBadge
                        label={r.evaluation_result}
                        tone={r.evaluation_result === "Pass" ? "gold" : "muted"}
                      />
                    </td>
                    <td className="px-3 py-3 font-mono text-muted">
                      {r.confusion_bucket ?? "—"}
                    </td>
                    <td className="px-3 py-3 font-mono text-muted">
                      {r.retrieval_hit === null ? "—" : r.retrieval_hit ? "Hit" : "Miss"}
                    </td>
                    <td className="px-3 py-3 font-mono text-muted">
                      {r.top_similarity_score.toFixed(3)}
                    </td>
                    <td className="px-3 py-3 font-mono text-muted">
                      {r.keyword_coverage === null ? "—" : r.keyword_coverage.toFixed(3)}
                    </td>
                    <td className="px-3 py-3 font-mono text-muted">
                      {r.token_f1 === null ? "—" : r.token_f1.toFixed(3)}
                    </td>
                    <td className="px-3 py-3 font-mono text-muted">
                      {r.grounding_score === null ? "—" : r.grounding_score.toFixed(3)}
                    </td>
                    <td className="px-4 py-3 text-foreground">{r.question}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {/* Saved History Table */}
      {runs.length > 0 ? (
        <div className="nexa-card overflow-x-auto rounded-2xl p-5">
          <div className="mb-3 text-xs font-semibold uppercase tracking-wider text-muted">
            Saved Evaluation History ({runs.length})
          </div>
          <table className="w-full min-w-[680px] border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-border-subtle text-subtle">
                <th className="py-2 pr-3">Timestamp</th>
                <th className="py-2 pr-3">Dataset / Document</th>
                <th className="py-2 pr-3">Top-K</th>
                <th className="py-2 pr-3">Model</th>
                <th className="py-2 pr-3">Hit Rate</th>
                <th className="py-2 pr-3">F1</th>
                <th className="py-2">Accuracy</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border-subtle">
              {runs.map((run, idx) => (
                <tr
                  key={run.id ?? idx}
                  onClick={() => setLatest(run)}
                  className="cursor-pointer hover:bg-surface-elevated/60"
                >
                  <td className="py-2 pr-3 font-mono text-muted">
                    {String(run.created_at ?? "").slice(0, 19)}
                  </td>
                  <td className="py-2 pr-3 text-foreground">
                    {run.summary_json.dataset_label ||
                      run.summary_json.document_name ||
                      "Standard Run"}
                  </td>
                  <td className="py-2 pr-3 font-mono text-muted">{run.top_k}</td>
                  <td className="py-2 pr-3 text-foreground">{run.model_name || "—"}</td>
                  <td className="py-2 pr-3 font-mono text-muted">
                    {run.summary_json.retrieval_evaluated > 0
                      ? fmtPct(run.summary_json.retrieval_hit_rate)
                      : "—"}
                  </td>
                  <td className="py-2 pr-3 font-mono text-muted">
                    {fmtPct(run.summary_json.f1_score)}
                  </td>
                  <td className="py-2 font-mono text-muted">
                    {fmtPct(run.summary_json.accuracy)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}
