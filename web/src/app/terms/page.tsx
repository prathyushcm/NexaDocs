import type { Metadata } from "next";
import Link from "next/link";
import { InfoShell } from "@/components/InfoShell";
import { PRIVACY_POLICY_VERSION } from "@/lib/auth/validation";

export const metadata: Metadata = { title: "Terms of Service — NexaDocs" };

export default function TermsPage() {
  return (
    <InfoShell
      title="Terms of Service"
      subtitle={`Version ${PRIVACY_POLICY_VERSION} · Effective Date: 2026-12-23`}
    >
      <div className="nexa-card space-y-5 rounded-2xl p-6 text-xs leading-relaxed text-muted">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-subtle pb-3">
          <span className="font-semibold text-foreground">
            Contact: Contact &amp; Support page
          </span>
          <Link href="/settings" className="font-semibold text-gold hover:underline">
            Manage Acceptance in Settings →
          </Link>
        </div>

        <section className="space-y-1.5">
          <h2 className="text-sm font-semibold text-foreground">1. Account &amp; Content Rights</h2>
          <p>
            By registering or using NexaDocs, you confirm that you hold rights to
            upload and process your documents and remain responsible for keeping
            your account credentials confidential.
          </p>
        </section>

        <section className="space-y-1.5">
          <h2 className="text-sm font-semibold text-foreground">2. Acceptable Use</h2>
          <p>
            You agree not to attempt cross-user access, abuse API rate limits,
            upload malware or spoofed binaries, or bypass authentication or
            security controls.
          </p>
        </section>

        <section className="space-y-1.5">
          <h2 className="text-sm font-semibold text-foreground">3. AI Outputs &amp; Accuracy</h2>
          <p>
            AI-generated answers may contain errors or omissions even when grounded
            in retrieved context. Verify important information directly against
            cited source excerpts before acting on it. Questions may be raised via
            the{" "}
            <Link href="/contact" className="font-medium text-gold hover:underline">
              Contact &amp; Support page
            </Link>
            .
          </p>
        </section>
      </div>
    </InfoShell>
  );
}
