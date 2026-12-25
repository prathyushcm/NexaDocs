import Link from "next/link";
import type { ReactNode } from "react";
import { BrandMark } from "./BrandMark";
import { Icon } from "./Icons";
import { ThemeToggle } from "./ThemeToggle";

export function AuthShell({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle: string;
  children: ReactNode;
}) {
  return (
    <div className="flex min-h-full flex-col bg-background text-foreground">
      <header className="border-b border-border-subtle">
        <div className="mx-auto flex h-16 max-w-5xl items-center justify-between px-5 sm:px-8">
          <Link href="/" className="flex items-center gap-3 hover:opacity-90">
            <BrandMark />
            <span className="text-base font-bold tracking-tight">NexaDocs</span>
          </Link>
          <div className="flex items-center gap-2.5">
            <ThemeToggle />
            <Link
              href="/"
              className="nexa-btn-secondary inline-flex h-9 items-center gap-1.5 rounded-lg px-3.5 text-sm font-medium"
            >
              <Icon name="arrowLeft" size={14} />
              Home
            </Link>
          </div>
        </div>
      </header>

      <main className="flex flex-1 items-center justify-center px-5 py-12 sm:py-16">
        <div className="w-full max-w-md">
          <div className="nexa-card rounded-2xl p-7 sm:p-8">
            <div className="mb-5">
              <h1 className="text-2xl font-bold tracking-tight text-foreground">
                {title}
              </h1>
              <p className="mt-1.5 text-sm text-muted">{subtitle}</p>
            </div>
            {children}
          </div>
          <p className="mt-5 text-center text-xs text-subtle">
            Protected by Supabase Authentication and PostgreSQL Row Level Security.
          </p>
        </div>
      </main>
    </div>
  );
}
