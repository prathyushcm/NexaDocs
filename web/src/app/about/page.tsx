import type { Metadata } from "next";
import { InfoShell } from "@/components/InfoShell";

export const metadata: Metadata = { title: "About — NexaDocs" };

export default function AboutPage() {
  return (
    <InfoShell
      title="About NexaDocs"
      subtitle="Your documents. Your knowledge. Intelligently connected."
    >
      <div className="nexa-card space-y-4 rounded-2xl p-6 text-sm leading-relaxed text-muted">
        <p className="text-foreground">
          NexaDocs is a document-based AI question-answering application built
          with Retrieval-Augmented Generation (RAG) using Next.js, TypeScript,
          Supabase Authentication, PostgreSQL with pgvector, private Supabase
          Storage, and the Google Gemini API.
        </p>
        <p>
          Users can upload PDF and TXT documents, extract and index semantic
          chunks strictly scoped to their account via Row Level Security, and
          receive source-cited answers with document names, page references, and
          expandable context excerpts.
        </p>
      </div>
    </InfoShell>
  );
}
