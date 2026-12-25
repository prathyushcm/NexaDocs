import type { Metadata } from "next";
import Link from "next/link";
import { InfoShell } from "@/components/InfoShell";

export const metadata: Metadata = { title: "Help Center — NexaDocs" };

const GUIDES = [
  ["Getting Started", "Create an account, confirm your email, and open Dashboard to monitor documents and service readiness.", "/dashboard"],
  ["Uploading Documents", "Upload text-based PDF or TXT files (up to 50 MB) directly to private storage via drag-and-drop or file picker.", "/documents"],
  ["Chat & Citations", "Ask questions in Chat Workspace. Expand citations underneath each response to inspect exact source excerpts.", "/chat"],
  ["Knowledge Base", "Filter registered documents, inspect stored chunks, and verify indexing status.", "/knowledge-base"],
  ["Running Evaluation", "Execute the 12-question evaluation benchmark to compute Hit Rate, Keyword Coverage, Token F1, and Grounding Score.", "/evaluation"],
  ["Profile & Preferences", "Update your display name, retrieval Top-K, similarity threshold, and chunking settings.", "/settings"],
] as const;

export default function HelpPage() {
  return (
    <InfoShell
      title="Help Center"
      subtitle="Step-by-step guidance for using NexaDocs."
    >
      <div className="grid gap-4 sm:grid-cols-2">
        {GUIDES.map(([title, body, href]) => (
          <div key={title} className="nexa-card rounded-2xl p-5">
            <h2 className="text-sm font-semibold text-foreground">{title}</h2>
            <p className="mt-2 text-xs leading-relaxed text-muted">{body}</p>
            <Link href={href} className="mt-3 inline-block text-xs font-semibold text-gold hover:underline">
              Open {title} →
            </Link>
          </div>
        ))}
      </div>
    </InfoShell>
  );
}
