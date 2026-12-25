import type { ReactNode } from "react";
import { Icon, type IconName } from "./Icons";
import { StatusBadge } from "./StatusBadge";

export function PageHeader({
  icon,
  title,
  description,
  badge,
  action,
}: {
  icon: IconName;
  title: string;
  description: string;
  badge?: string;
  action?: ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-col gap-4 border-b border-border-subtle pb-5 sm:flex-row sm:items-center sm:justify-between">
      <div className="flex items-start gap-3.5">
        <div className="mt-0.5 inline-flex h-10 w-10 items-center justify-center rounded-xl border border-border-subtle bg-surface-elevated text-gold">
          <Icon name={icon} size={18} />
        </div>
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-xl font-bold tracking-tight text-foreground sm:text-2xl">
              {title}
            </h1>
            {badge ? <StatusBadge label={badge} tone="gold" /> : null}
          </div>
          <p className="mt-1 text-sm text-muted">{description}</p>
        </div>
      </div>
      {action ? <div className="flex flex-wrap items-center gap-2">{action}</div> : null}
    </div>
  );
}
