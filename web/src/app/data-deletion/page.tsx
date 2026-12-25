import type { Metadata } from "next";
import { InfoShell } from "@/components/InfoShell";

export const metadata: Metadata = { title: "Data Deletion — NexaDocs" };

export default function DataDeletionPage() {
  return (
    <InfoShell
      title="Data Deletion"
      subtitle="How documents and account data are handled."
    >
      <div className="nexa-card space-y-3 rounded-2xl p-6 text-xs leading-relaxed text-muted">
        <p>
          Individual documents can be deleted directly on the Documents page,
          removing the private Storage object first and cascading deletion
          across document metadata, processing jobs, chunks, and embeddings.
        </p>
        <p>
          Secure full Supabase Auth account deletion requires a privileged
          server-side admin endpoint or Edge Function holding the service-role
          key (never exposed in browser code). Until that endpoint is approved
          and deployed, account deletion requests can be raised via the Contact
          &amp; Support page.
        </p>
      </div>
    </InfoShell>
  );
}
