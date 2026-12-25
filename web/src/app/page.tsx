import Link from "next/link";
import { BrandMark } from "@/components/BrandMark";
import { Icon } from "@/components/Icons";
import { StatusBadge } from "@/components/StatusBadge";
import { ThemeToggle } from "@/components/ThemeToggle";

const FEATURES = [
  {
    icon: "documents" as const,
    title: "Structured Document Management",
    description:
      "Organize PDF and TXT files in private per-user storage with validation checks, duplicate detection, and clear processing states.",
  },
  {
    icon: "layers" as const,
    title: "Contextual Question Answering",
    description:
      "Ask natural-language questions against your indexed documents using semantic vector retrieval and Retrieval-Augmented Generation.",
  },
  {
    icon: "quote" as const,
    title: "Verifiable Source Citations",
    description:
      "Inspect cited filenames, page references, and retrieved passage excerpts alongside every response instead of relying on ungrounded text.",
  },
  {
    icon: "chat" as const,
    title: "Persistent Chat History",
    description:
      "Continue conversations across sessions, start fresh threads, and review previous questions within your isolated account workspace.",
  },
];

const STEPS = [
  {
    step: "01",
    title: "Create your account",
    description:
      "Sign up to provision a private workspace scoped to your authenticated user identity.",
  },
  {
    step: "02",
    title: "Upload PDF or TXT files",
    description:
      "Documents are validated, extracted, cleaned, split into overlapping chunks, and indexed for semantic search.",
  },
  {
    step: "03",
    title: "Ask grounded questions",
    description:
      "Your question retrieves the most relevant passages from your own documents before generating a cited answer.",
  },
  {
    step: "04",
    title: "Verify every answer",
    description:
      "Expand retrieved excerpts to confirm exact wording and run evaluation checks to measure retrieval quality.",
  },
];

const SECURITY_POINTS = [
  {
    icon: "shield" as const,
    title: "Per-User Data Isolation",
    description:
      "Documents, chunks, embeddings, conversations, and evaluation runs are scoped strictly to the owning user account with PostgreSQL Row Level Security.",
  },
  {
    icon: "lock" as const,
    title: "Server-Side Secret Boundaries",
    description:
      "LLM API keys, SMTP credentials, and privileged tokens remain server-only and are never embedded in browser JavaScript or responses.",
  },
  {
    icon: "database" as const,
    title: "Private File Storage",
    description:
      "Uploaded documents live in a private storage bucket under user-scoped paths rather than public URLs.",
  },
];

export default function LandingPage() {
  return (
    <div className="flex min-h-full flex-col bg-background text-foreground">
      {/* Header */}
      <header className="sticky top-0 z-30 border-b border-border-subtle bg-background/90 backdrop-blur-md">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-5 sm:px-8">
          <Link
            href="/"
            className="flex shrink-0 items-center gap-3 transition-opacity hover:opacity-90"
          >
            <BrandMark />
            <div className="leading-tight">
              <div className="text-base font-bold tracking-tight text-foreground">
                NexaDocs
              </div>
              <div className="hidden text-[11px] font-medium text-muted lg:block">
                Intelligent Document Workspace
              </div>
            </div>
          </Link>

          <nav
            aria-label="Primary navigation"
            className="hidden items-center gap-5 text-sm font-medium text-muted whitespace-nowrap lg:flex"
          >
            <a href="#features" className="transition-colors hover:text-gold">
              Features
            </a>
            <a href="#how-it-works" className="transition-colors hover:text-gold">
              How It Works
            </a>
            <a href="#security" className="transition-colors hover:text-gold">
              Security
            </a>
            <Link
              href="/dashboard"
              className="transition-colors hover:text-gold"
            >
              Dashboard
            </Link>
          </nav>

          <div className="flex shrink-0 items-center gap-2.5 whitespace-nowrap">
            <ThemeToggle className="shrink-0" />
            <Link
              href="/login"
              className="nexa-btn-secondary inline-flex h-9 items-center justify-center rounded-lg px-3.5 text-sm font-medium whitespace-nowrap"
            >
              Sign In
            </Link>
            <Link
              href="/signup"
              className="nexa-btn-primary hidden h-9 items-center justify-center rounded-lg px-4 text-sm font-semibold whitespace-nowrap sm:inline-flex"
            >
              Get Started
            </Link>
          </div>
        </div>
      </header>

      <main className="flex-1">
        {/* Hero */}
        <section className="mx-auto grid max-w-6xl items-center gap-12 px-5 py-16 sm:px-8 sm:py-24 lg:grid-cols-[1.15fr_0.85fr]">
          <div>
            <StatusBadge
              label="Multi-User RAG Workspace"
              tone="gold"
            />
            <h1 className="mt-5 text-3xl font-bold tracking-tight text-foreground sm:text-5xl sm:leading-[1.1]">
              Ask questions directly against your private documents.
            </h1>
            <p className="mt-4 max-w-xl text-base leading-relaxed text-muted sm:text-lg">
              NexaDocs is a Retrieval-Augmented Generation workspace designed for
              uploading PDF and TXT documents, searching relevant passages, and
              reviewing answers grounded in verifiable source citations.
            </p>

            <div className="mt-8 flex flex-wrap items-center gap-3">
              <Link
                href="/signup"
                className="nexa-btn-primary inline-flex h-11 items-center justify-center gap-2 rounded-xl px-6 text-sm font-semibold"
              >
                Get Started
                <Icon name="arrowRight" size={16} />
              </Link>
              <Link
                href="/login"
                className="nexa-btn-secondary inline-flex h-11 items-center justify-center rounded-xl px-6 text-sm font-medium"
              >
                Sign In
              </Link>
              <Link
                href="/about"
                className="inline-flex h-11 items-center justify-center px-3 text-sm font-medium text-muted transition-colors hover:text-gold"
              >
                Learn More
              </Link>
            </div>
          </div>

          {/* Calm structured product preview panel (explicitly illustrative) */}
          <div className="nexa-card rounded-2xl p-6">
            <div className="mb-4 flex items-center justify-between border-b border-border-subtle pb-3">
              <span className="text-xs font-semibold uppercase tracking-wider text-gold">
                Workspace Preview · Illustrative
              </span>
              <span className="text-[11px] text-subtle">Not live data</span>
            </div>

            <div className="space-y-4">
              <div className="ml-auto max-w-[85%] rounded-2xl rounded-tr-sm border border-gold/30 bg-gold-soft px-4 py-3 text-sm text-foreground">
                How does NexaDocs link answers back to my uploaded files?
              </div>

              <div className="rounded-2xl rounded-tl-sm border border-border-subtle bg-surface-elevated p-4">
                <div className="mb-2 flex items-center gap-2 text-xs font-semibold text-foreground">
                  <span className="inline-flex h-5 w-5 items-center justify-center rounded bg-gold text-[10px] font-bold text-[#101010]">
                    N
                  </span>
                  NexaDocs Assistant
                </div>
                <p className="text-sm leading-relaxed text-muted">
                  Each response is generated from top-matching document chunks
                  and displays source labels underneath so you can inspect the
                  exact page and passage text.
                </p>
                <div className="mt-3 flex flex-wrap gap-2">
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-border-strong bg-surface px-2.5 py-1 text-[11px] text-muted">
                    <Icon name="file" size={12} className="text-gold" />
                    example_notes.pdf · p.3
                  </span>
                  <span className="inline-flex items-center gap-1.5 rounded-full border border-border-strong bg-surface px-2.5 py-1 text-[11px] text-muted">
                    <Icon name="file" size={12} className="text-gold" />
                    example_guide.txt
                  </span>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Features */}
        <section
          id="features"
          className="border-t border-border-subtle bg-surface/40 py-16 sm:py-20"
        >
          <div className="mx-auto max-w-6xl px-5 sm:px-8">
            <div className="max-w-2xl">
              <div className="text-xs font-semibold uppercase tracking-widest text-gold">
                Features
              </div>
              <h2 className="mt-2 text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
                Designed for accurate, inspectable document work
              </h2>
              <p className="mt-3 text-sm leading-relaxed text-muted sm:text-base">
                Every workflow keeps your source material visible—from upload
                status through retrieved excerpts and citation checks.
              </p>
            </div>

            <div className="mt-10 grid gap-5 sm:grid-cols-2">
              {FEATURES.map((item) => (
                <article
                  key={item.title}
                  className="nexa-card rounded-2xl p-6 transition-colors hover:border-gold/40"
                >
                  <div className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-border-subtle bg-surface-elevated text-gold">
                    <Icon name={item.icon} size={18} />
                  </div>
                  <h3 className="mt-4 text-base font-semibold text-foreground">
                    {item.title}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-muted">
                    {item.description}
                  </p>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* How It Works */}
        <section id="how-it-works" className="border-t border-border-subtle py-16 sm:py-20">
          <div className="mx-auto max-w-6xl px-5 sm:px-8">
            <div className="max-w-2xl">
              <div className="text-xs font-semibold uppercase tracking-widest text-gold">
                How It Works
              </div>
              <h2 className="mt-2 text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
                A transparent Retrieval-Augmented Generation flow
              </h2>
            </div>

            <div className="mt-10 grid gap-5 sm:grid-cols-2 lg:grid-cols-4">
              {STEPS.map((item) => (
                <div
                  key={item.step}
                  className="nexa-card rounded-2xl p-5"
                >
                  <div className="font-mono text-xs font-semibold text-gold">
                    STEP {item.step}
                  </div>
                  <h3 className="mt-2.5 text-sm font-semibold text-foreground">
                    {item.title}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-muted">
                    {item.description}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Privacy & Security */}
        <section
          id="security"
          className="border-t border-border-subtle bg-surface/40 py-16 sm:py-20"
        >
          <div className="mx-auto max-w-6xl px-5 sm:px-8">
            <div className="max-w-2xl">
              <div className="text-xs font-semibold uppercase tracking-widest text-gold">
                Privacy &amp; Security
              </div>
              <h2 className="mt-2 text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
                Built around user isolation and honest boundaries
              </h2>
              <p className="mt-3 text-sm leading-relaxed text-muted sm:text-base">
                Backend integration follows strict least-privilege defaults.
                Documents inside retrieved context are treated as untrusted data
                rather than executable instructions.
              </p>
            </div>

            <div className="mt-10 grid gap-5 md:grid-cols-3">
              {SECURITY_POINTS.map((point) => (
                <div key={point.title} className="nexa-card rounded-2xl p-6">
                  <div className="inline-flex h-10 w-10 items-center justify-center rounded-xl border border-border-subtle bg-surface-elevated text-gold">
                    <Icon name={point.icon} size={18} />
                  </div>
                  <h3 className="mt-4 text-base font-semibold text-foreground">
                    {point.title}
                  </h3>
                  <p className="mt-2 text-sm leading-relaxed text-muted">
                    {point.description}
                  </p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Bottom CTA */}
        <section className="border-t border-border-subtle py-14 sm:py-16">
          <div className="mx-auto flex max-w-6xl flex-col items-start justify-between gap-6 px-5 sm:flex-row sm:items-center sm:px-8">
            <div>
              <h2 className="text-xl font-bold tracking-tight text-foreground sm:text-2xl">
                Ready to query your documents?
              </h2>
              <p className="mt-1 text-sm text-muted">
                Create an account to upload PDF or TXT files into your isolated
                workspace and get source-cited answers.
              </p>
            </div>
            <div className="flex flex-wrap gap-3">
              <Link
                href="/signup"
                className="nexa-btn-primary inline-flex h-10 items-center justify-center rounded-lg px-5 text-sm font-semibold"
              >
                Create Account
              </Link>
              <Link
                href="/login"
                className="nexa-btn-secondary inline-flex h-10 items-center justify-center rounded-lg px-5 text-sm font-medium"
              >
                Sign In
              </Link>
            </div>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="border-t border-border-subtle bg-surface">
        <div className="mx-auto grid max-w-6xl gap-8 px-5 py-10 sm:grid-cols-2 sm:px-8 md:grid-cols-4">
          <div>
            <div className="flex items-center gap-2.5">
              <BrandMark />
              <span className="text-sm font-bold text-foreground">NexaDocs</span>
            </div>
            <p className="mt-3 text-xs leading-relaxed text-muted">
              Your documents. Your knowledge. Intelligently connected.
            </p>
          </div>

          <div>
            <div className="text-xs font-semibold uppercase tracking-wider text-gold">
              Product
            </div>
            <ul className="mt-3 space-y-2 text-sm text-muted">
              <li>
                <a href="#features" className="hover:text-gold">
                  Features
                </a>
              </li>
              <li>
                <a href="#how-it-works" className="hover:text-gold">
                  How It Works
                </a>
              </li>
              <li>
                <a href="#security" className="hover:text-gold">
                  Security
                </a>
              </li>
            </ul>
          </div>

          <div>
            <div className="text-xs font-semibold uppercase tracking-wider text-gold">
              Help &amp; Legal
            </div>
            <ul className="mt-3 space-y-2 text-sm text-muted">
              <li>
                <Link href="/about" className="hover:text-gold">
                  About NexaDocs
                </Link>
              </li>
              <li>
                <Link href="/help" className="hover:text-gold">
                  Help Center
                </Link>
              </li>
              <li>
                <Link href="/faq" className="hover:text-gold">
                  FAQ
                </Link>
              </li>
              <li>
                <Link href="/contact" className="hover:text-gold">
                  Contact &amp; Support
                </Link>
              </li>
              <li>
                <Link href="/privacy" className="hover:text-gold">
                  Privacy Policy
                </Link>
              </li>
              <li>
                <Link href="/terms" className="hover:text-gold">
                  Terms of Service
                </Link>
              </li>
              <li>
                <Link href="/data-deletion" className="hover:text-gold">
                  Data Deletion
                </Link>
              </li>
            </ul>
          </div>

          <div>
            <div className="text-xs font-semibold uppercase tracking-wider text-gold">
              Account
            </div>
            <ul className="mt-3 space-y-2 text-sm text-muted">
              <li>
                <Link href="/login" className="hover:text-gold">
                  Sign In
                </Link>
              </li>
              <li>
                <Link href="/signup" className="hover:text-gold">
                  Create Account
                </Link>
              </li>
              <li>
                <Link href="/forgot-password" className="hover:text-gold">
                  Reset Password
                </Link>
              </li>
            </ul>
          </div>
        </div>

        <div className="border-t border-border-subtle px-5 py-5 text-center text-xs text-subtle sm:px-8">
          <div>© 2026 NexaDocs · Your documents. Your knowledge. Intelligently connected.</div>
          <div className="mt-1.5">
            <a
              href="https://www.linkedin.com/in/prathyush-cm-6208b0320/"
              target="_blank"
              rel="noopener noreferrer"
              className="font-medium text-muted transition-colors hover:text-gold"
            >
              Developed by Prathyush
            </a>
          </div>
        </div>
      </footer>
    </div>
  );
}
