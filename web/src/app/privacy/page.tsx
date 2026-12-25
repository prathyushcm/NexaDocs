import type { Metadata } from "next";
import Link from "next/link";
import { InfoShell } from "@/components/InfoShell";
import { PRIVACY_POLICY_VERSION } from "@/lib/auth/validation";

export const metadata: Metadata = { title: "Privacy Policy — NexaDocs" };

export default function PrivacyPage() {
  return (
    <InfoShell
      title="Privacy Policy"
      subtitle={`Version ${PRIVACY_POLICY_VERSION} · Effective Date: 2026-12-23`}
    >
      <div className="nexa-card space-y-5 rounded-2xl p-6 text-xs leading-relaxed text-muted">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-subtle pb-3">
          <span className="font-semibold text-foreground">
            Privacy Contact: Contact &amp; Support page
          </span>
          <Link href="/settings" className="font-semibold text-gold hover:underline">
            Manage Acceptance in Settings →
          </Link>
        </div>

        <section className="space-y-1.5">
          <h2 className="text-sm font-semibold text-foreground">1. Information Collected</h2>
          <p>
            NexaDocs stores only the data required to operate your document Q&amp;A
            workspace: account profile metadata, uploaded PDF/TXT files in private
            per-user Storage (<code className="font-mono">nexadocs-files</code>),
            extracted text chunks and 384-dimensional embeddings, chat conversations
            and messages, evaluation runs, versioned policy acceptance records, and
            support ticket references.
          </p>
        </section>

        <section className="space-y-1.5">
          <h2 className="text-sm font-semibold text-foreground">2. AI Processing &amp; Third Parties</h2>
          <p>
            Questions and retrieved document excerpts are sent server-side to the
            configured Google Gemini API endpoint strictly to generate answers. Do
            not upload highly confidential material when using free-tier external
            LLM APIs whose terms allow model improvement.
          </p>
        </section>

        <section className="space-y-1.5">
          <h2 className="text-sm font-semibold text-foreground">3. Versioned Consent &amp; Deletion</h2>
          <p>
            Accepted versions are stored in your account with an immutable UTC
            timestamp and will not re-prompt until a new version is published.
            Individual documents can be deleted directly on the Documents page.
            Privacy questions or manual account deletion requests may be submitted
            through the{" "}
            <Link href="/contact" className="font-medium text-gold hover:underline">
              Contact &amp; Support page
            </Link>{" "}
            (retaining your <code className="font-mono">NX-</code> ticket reference).
          </p>
        </section>
      </div>
    </InfoShell>
  );
}
