export type BadgeTone = "gold" | "neutral" | "muted" | "warning";

const TONE_CLASSES: Record<BadgeTone, string> = {
  gold: "border-gold/40 bg-gold-soft text-gold",
  neutral: "border-border-strong bg-surface-elevated text-foreground",
  muted: "border-border-subtle bg-surface-elevated text-muted",
  warning: "border-gold-rich/50 bg-gold-soft text-foreground",
};

export function StatusBadge({
  label,
  tone = "neutral",
}: {
  label: string;
  tone?: BadgeTone;
}) {
  return (
    <span
      className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-[11px] font-semibold tracking-wide whitespace-nowrap ${TONE_CLASSES[tone]}`}
    >
      {label}
    </span>
  );
}
