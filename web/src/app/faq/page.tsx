import type { Metadata } from "next";
import { InfoShell } from "@/components/InfoShell";

export const metadata: Metadata = { title: "FAQ — NexaDocs" };

const FAQS = [
  ["What is NexaDocs?", "NexaDocs is a multi-user Retrieval-Augmented Generation (RAG) document workspace for uploading PDF and TXT files and asking source-cited questions."],
  ["Which file formats are supported?", "Text-based PDF (.pdf) and plain-text (.txt) files up to 50 MB each. Binary/spoofed payloads are rejected."],
  ["Can other users access my documents?", "No. Every database query, vector RPC call, and private Storage path is isolated to the authenticated user using PostgreSQL Row Level Security."],
  ["Why might an answer be unavailable?", "Either no relevant passage exists in your indexed documents (NexaDocs abstains rather than fabricating claims), or the embedding/LLM service is unavailable."],
  ["How are embeddings generated?", "Documents and queries use 384-dimensional L2-normalized vectors compatible with all-MiniLM-L6-v2 and the existing pgvector schema."],
  ["How do I contact support?", "Use the Contact & Support page to submit a request and receive an NX- ticket reference."],
] as const;

export default function FaqPage() {
  return (
    <InfoShell
      title="Frequently Asked Questions"
      subtitle="Clear answers about how NexaDocs works."
    >
      <div className="space-y-3">
        {FAQS.map(([q, a]) => (
          <details key={q} className="nexa-card rounded-2xl p-5">
            <summary className="cursor-pointer text-sm font-semibold text-foreground">
              {q}
            </summary>
            <p className="mt-2.5 text-xs leading-relaxed text-muted">{a}</p>
          </details>
        ))}
      </div>
    </InfoShell>
  );
}
