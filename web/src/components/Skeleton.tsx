export function CardSkeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div
      role="status"
      aria-label="Loading content"
      className="nexa-card animate-pulse space-y-3 rounded-2xl p-5"
    >
      <div className="h-3.5 w-32 rounded bg-surface-elevated" />
      {Array.from({ length: rows }).map((_, i) => (
        <div
          key={i}
          className="h-3 rounded bg-surface-elevated"
          style={{ width: `${Math.max(45, 95 - i * 16)}%` }}
        />
      ))}
    </div>
  );
}

export function MetricGridSkeleton({ count = 4 }: { count?: number }) {
  return (
    <div
      role="status"
      aria-label="Loading metrics"
      className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4"
    >
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="nexa-card animate-pulse rounded-2xl p-5">
          <div className="h-3 w-24 rounded bg-surface-elevated" />
          <div className="mt-3 h-7 w-20 rounded bg-surface-elevated" />
          <div className="mt-2 h-2.5 w-28 rounded bg-surface-elevated" />
        </div>
      ))}
    </div>
  );
}

export function ChartGridSkeleton() {
  return (
    <div
      role="status"
      aria-label="Loading charts"
      className="grid gap-5 lg:grid-cols-2"
    >
      {[0, 1].map((i) => (
        <div key={i} className="nexa-card animate-pulse rounded-2xl p-5">
          <div className="h-3.5 w-40 rounded bg-surface-elevated" />
          <div className="mt-5 flex h-40 items-end gap-3">
            {[45, 72, 60, 88, 52].map((pct, j) => (
              <div
                key={j}
                className="flex-1 rounded-t-md bg-surface-elevated"
                style={{ height: `${pct}%` }}
              />
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
