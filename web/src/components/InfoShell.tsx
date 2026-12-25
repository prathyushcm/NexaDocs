import Link from "next/link";
import type { ReactNode } from "react";
import { BrandMark } from "./BrandMark";
import { Icon } from "./Icons";
import { ThemeToggle } from "./ThemeToggle";

export function InfoShell({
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
      <header className="sticky top-0 z-20 border-b border-border-subtle bg-background/90 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-5xl items-center justify-between gap-4 px-5 sm:px-8">
          <Link href="/" className="flex items-center gap-3 hover:opacity-90">
            <BrandMark />
            <span className="text-base font-bold tracking-tight">NexaDocs</span>
          </Link>
          <div className="flex items-center gap-2.5">
            <ThemeToggle />
            <Link
              href="/dashboard"
              className="nexa-btn-secondary inline-flex h-9 items-center gap-1.5 rounded-lg px-3.5 text-xs font-medium"
            >
              <Icon name="arrowLeft" size={14} />
              Workspace
            </Link>
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-4xl flex-1 px-5 py-10 sm:px-8 sm:py-12">
        <h1 className="text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
          {title}
        </h1>
        <p className="mt-2 text-sm text-muted">{subtitle}</p>
        <div className="mt-8">{children}</div>
      </main>

      <footer className="border-t border-border-subtle px-5 py-5 text-center text-xs text-subtle">
        <div className="mb-2 flex flex-wrap items-center justify-center gap-4 text-muted">
          <Link href="/about" className="hover:text-gold">About</Link>
          <Link href="/help" className="hover:text-gold">Help</Link>
          <Link href="/faq" className="hover:text-gold">FAQ</Link>
          <Link href="/privacy" className="hover:text-gold">Privacy Policy</Link>
          <Link href="/terms" className="hover:text-gold">Terms of Service</Link>
          <Link href="/contact" className="hover:text-gold">Contact &amp; Support</Link>
        </div>
        <div>
          © 2026 NexaDocs ·{" "}
          <a
            href="https://www.linkedin.com/in/prathyush-cm-6208b0320/"
            target="_blank"
            rel="noopener noreferrer"
            className="font-medium text-muted hover:text-gold"
          >
            Developed by Prathyush
          </a>
        </div>
      </footer>
    </div>
  );
}
