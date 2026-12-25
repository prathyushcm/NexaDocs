"use client";

import type {
  ConfusionMatrixCounts,
  EvaluationSummary,
  QuestionEvalResult,
} from "@/lib/evaluation/evaluator";

export interface HistoryPoint {
  label: string;
  timestamp: string;
  hitRate: number;
  grounding: number | null;
  f1: number | null;
  accuracy: number | null;
}

export function MetricsOverviewChart({
  summary,
}: {
  summary: EvaluationSummary;
}) {
  const rows: { label: string; value: number | null; note: string }[] = [
    { label: "Precision", value: summary.precision, note: "TP / (TP + FP)" },
    { label: "Recall", value: summary.recall, note: "TP / (TP + FN)" },
    { label: "F1-Score", value: summary.f1_score, note: "Harmonic mean of P & R" },
    { label: "Accuracy", value: summary.accuracy, note: "(TP + TN) / Total" },
    {
      label: "Retrieval Hit Rate",
      value: summary.retrieval_evaluated > 0 ? summary.retrieval_hit_rate : null,
      note: `${summary.retrieval_hits}/${summary.retrieval_evaluated} in-scope`,
    },
    { label: "Keyword Coverage", value: summary.avg_keyword_coverage, note: "Mean expected terms" },
    { label: "Token F1", value: summary.avg_token_f1, note: "Answer word overlap" },
    { label: "Grounding Score", value: summary.avg_grounding_score, note: "Supported by context" },
  ];

  return (
    <div
      className="nexa-card rounded-2xl p-5"
      role="img"
      aria-label="Evaluation metrics bar chart"
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">
          Metrics Breakdown
        </h3>
        <span className="text-[11px] text-subtle">
          Actual computed values (0–100%)
        </span>
      </div>
      <div className="space-y-3">
        {rows.map((row) => {
          const pct =
            row.value !== null ? Math.max(0, Math.min(100, row.value * 100)) : null;
          return (
            <div key={row.label} className="space-y-1">
              <div className="flex items-center justify-between gap-2 text-xs">
                <span className="font-medium text-foreground">
                  {row.label}{" "}
                  <span className="text-[10px] font-normal text-subtle">
                    ({row.note})
                  </span>
                </span>
                <span className="font-mono font-semibold text-gold">
                  {pct !== null ? `${pct.toFixed(1)}%` : "N/A"}
                </span>
              </div>
              <div className="h-2.5 w-full overflow-hidden rounded-full bg-surface-elevated">
                {pct !== null ? (
                  <div
                    className="h-full rounded-full bg-gold transition-all duration-300"
                    style={{ width: `${Math.max(2, pct)}%` }}
                  />
                ) : null}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function ConfusionMatrixCard({
  matrix,
}: {
  matrix: ConfusionMatrixCounts | null;
}) {
  if (!matrix) {
    return (
      <div className="nexa-card flex flex-col justify-between rounded-2xl p-5">
        <div>
          <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">
            Confusion Matrix
          </h3>
          <p className="mt-3 text-xs leading-relaxed text-subtle">
            Confusion matrix (TP / FP / FN / TN) requires a ground-truth
            evaluation run with LLM answers. Run Custom Ground-Truth or the
            Built-in 12-Question Benchmark to populate real counts.
          </p>
        </div>
        <div className="mt-5 grid grid-cols-2 gap-2.5 opacity-60">
          {["TP", "FN", "FP", "TN"].map((lbl) => (
            <div
              key={lbl}
              className="rounded-xl border border-dashed border-border-strong bg-surface-input p-4 text-center"
            >
              <div className="font-mono text-[11px] text-subtle">{lbl}</div>
              <div className="mt-1 font-mono text-lg font-bold text-muted">—</div>
            </div>
          ))}
        </div>
      </div>
    );
  }

  const total = matrix.tp + matrix.fp + matrix.fn + matrix.tn;
  const pct = (n: number) => (total > 0 ? `${((n / total) * 100).toFixed(1)}%` : "0.0%");

  return (
    <div
      className="nexa-card rounded-2xl p-5"
      role="img"
      aria-label={`Confusion matrix: TP ${matrix.tp}, FN ${matrix.fn}, FP ${matrix.fp}, TN ${matrix.tn}`}
    >
      <div className="mb-4 flex items-center justify-between gap-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">
          Confusion Matrix
        </h3>
        <span className="font-mono text-[11px] text-subtle">n = {total}</span>
      </div>

      <div className="grid grid-cols-[auto_1fr_1fr] items-stretch gap-2 text-xs">
        <div />
        <div className="pb-1 text-center text-[10px] font-semibold uppercase tracking-wider text-subtle">
          Pred: Answered
        </div>
        <div className="pb-1 text-center text-[10px] font-semibold uppercase tracking-wider text-subtle">
          Pred: Refused
        </div>

        <div className="flex items-center pr-2 text-[10px] font-semibold uppercase tracking-wider text-subtle">
          Actual In-Scope
        </div>
        <div className="rounded-xl border border-gold/50 bg-gold-soft p-3.5 text-center">
          <div className="font-mono text-[10px] font-semibold text-gold">TP</div>
          <div className="mt-1 font-mono text-2xl font-bold text-foreground">
            {matrix.tp}
          </div>
          <div className="font-mono text-[10px] text-muted">{pct(matrix.tp)}</div>
        </div>
        <div className="rounded-xl border border-border-strong bg-surface-elevated p-3.5 text-center">
          <div className="font-mono text-[10px] font-semibold text-muted">FN</div>
          <div className="mt-1 font-mono text-2xl font-bold text-foreground">
            {matrix.fn}
          </div>
          <div className="font-mono text-[10px] text-subtle">{pct(matrix.fn)}</div>
        </div>

        <div className="flex items-center pr-2 text-[10px] font-semibold uppercase tracking-wider text-subtle">
          Actual Out-of-Scope
        </div>
        <div className="rounded-xl border border-border-strong bg-surface-elevated p-3.5 text-center">
          <div className="font-mono text-[10px] font-semibold text-muted">FP</div>
          <div className="mt-1 font-mono text-2xl font-bold text-foreground">
            {matrix.fp}
          </div>
          <div className="font-mono text-[10px] text-subtle">{pct(matrix.fp)}</div>
        </div>
        <div className="rounded-xl border border-gold/50 bg-gold-soft p-3.5 text-center">
          <div className="font-mono text-[10px] font-semibold text-gold">TN</div>
          <div className="mt-1 font-mono text-2xl font-bold text-foreground">
            {matrix.tn}
          </div>
          <div className="font-mono text-[10px] text-muted">{pct(matrix.tn)}</div>
        </div>
      </div>

      <p className="mt-3 text-[11px] leading-relaxed text-subtle">
        In-scope = expected to be answered from selected document(s). Out-of-scope =
        expected refusal when absent from document context.
      </p>
    </div>
  );
}

export function PerQuestionScoresChart({
  results,
}: {
  results: readonly QuestionEvalResult[];
}) {
  return (
    <div
      className="nexa-card rounded-2xl p-5"
      role="img"
      aria-label="Per-question similarity and grounding bar chart"
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">
          Per-Question Similarity &amp; Grounding
        </h3>
        <div className="flex items-center gap-3 text-[11px] text-subtle">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-xs bg-gold" />
            Similarity
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-xs border border-gold/70 bg-surface-elevated" />
            Grounding
          </span>
        </div>
      </div>

      <div className="overflow-x-auto pb-1">
        <div
          className="flex h-44 items-end gap-3"
          style={{ minWidth: `${Math.max(320, results.length * 46)}px` }}
        >
          {results.map((r) => {
            const simPct = Math.max(2, Math.min(100, Math.round((r.top_similarity_score ?? 0) * 100)));
            const grdPct =
              r.grounding_score !== null
                ? Math.max(2, Math.min(100, Math.round(r.grounding_score * 100)))
                : null;
            return (
              <div
                key={r.question_id}
                className="flex flex-1 flex-col items-center gap-1.5"
              >
                <div className="flex h-36 w-full items-end justify-center gap-1">
                  <div
                    title={`${r.question_id} Similarity: ${r.top_similarity_score.toFixed(3)}`}
                    style={{ height: `${simPct}%` }}
                    className="w-3 rounded-t-sm bg-gold transition-all"
                  />
                  {grdPct !== null ? (
                    <div
                      title={`${r.question_id} Grounding: ${r.grounding_score?.toFixed(3)}`}
                      style={{ height: `${grdPct}%` }}
                      className="w-3 rounded-t-sm border border-gold/70 bg-surface-elevated transition-all"
                    />
                  ) : null}
                </div>
                <span className="font-mono text-[10px] text-subtle">
                  {r.question_id}
                </span>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}

export function EvaluationHistoryChart({
  points,
}: {
  points: readonly HistoryPoint[];
}) {
  if (points.length === 0) return null;

  const width = 560;
  const height = 180;
  const padX = 36;
  const padY = 20;
  const innerW = width - padX * 2;
  const innerH = height - padY * 2;

  const xFor = (i: number) =>
    points.length === 1 ? padX + innerW / 2 : padX + (i / (points.length - 1)) * innerW;
  const yFor = (val: number) =>
    padY + innerH - Math.max(0, Math.min(1, val)) * innerH;

  const buildPath = (getter: (p: HistoryPoint) => number | null): string => {
    const coords: string[] = [];
    points.forEach((p, idx) => {
      const v = getter(p);
      if (v !== null) coords.push(`${xFor(idx).toFixed(1)},${yFor(v).toFixed(1)}`);
    });
    return coords.join(" ");
  };

  const hitLine = buildPath((p) => p.hitRate);
  const f1Line = buildPath((p) => p.f1);
  const accLine = buildPath((p) => p.accuracy);

  return (
    <div
      className="nexa-card rounded-2xl p-5"
      role="img"
      aria-label="Evaluation history trend chart"
    >
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-muted">
          Evaluation History Trend ({points.length} run{points.length === 1 ? "" : "s"})
        </h3>
        <div className="flex flex-wrap items-center gap-3 text-[11px] text-subtle">
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-[#c6a15b]" />
            Hit Rate
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-[#e8e7e3]" />
            F1-Score
          </span>
          <span className="inline-flex items-center gap-1.5">
            <span className="h-2 w-2 rounded-full bg-[#8c8a84]" />
            Accuracy
          </span>
        </div>
      </div>

      <div className="overflow-x-auto">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          className="h-44 w-full min-w-[340px]"
        >
          {[0, 0.25, 0.5, 0.75, 1].map((tick) => {
            const y = yFor(tick);
            return (
              <g key={tick}>
                <line
                  x1={padX}
                  x2={width - padX}
                  y1={y}
                  y2={y}
                  stroke="var(--border-subtle)"
                  strokeDasharray="3 3"
                />
                <text
                  x={padX - 6}
                  y={y + 3}
                  textAnchor="end"
                  fontSize="9"
                  fill="var(--subtle)"
                >
                  {Math.round(tick * 100)}%
                </text>
              </g>
            );
          })}

          {hitLine ? (
            <polyline
              fill="none"
              stroke="#c6a15b"
              strokeWidth="2"
              points={hitLine}
            />
          ) : null}
          {f1Line ? (
            <polyline
              fill="none"
              stroke="var(--foreground)"
              strokeWidth="1.75"
              strokeDasharray="4 3"
              points={f1Line}
            />
          ) : null}
          {accLine ? (
            <polyline
              fill="none"
              stroke="var(--muted)"
              strokeWidth="1.5"
              points={accLine}
            />
          ) : null}

          {points.map((p, i) => (
            <g key={`${p.timestamp}-${i}`}>
              <circle cx={xFor(i)} cy={yFor(p.hitRate)} r="3.5" fill="#c6a15b">
                <title>{`${p.label}: Hit Rate ${(p.hitRate * 100).toFixed(1)}%`}</title>
              </circle>
              {p.f1 !== null ? (
                <circle cx={xFor(i)} cy={yFor(p.f1)} r="3" fill="var(--foreground)">
                  <title>{`${p.label}: F1 ${(p.f1 * 100).toFixed(1)}%`}</title>
                </circle>
              ) : null}
              <text
                x={xFor(i)}
                y={height - 4}
                textAnchor="middle"
                fontSize="9"
                fill="var(--subtle)"
              >
                {p.label}
              </text>
            </g>
          ))}
        </svg>
      </div>
    </div>
  );
}
