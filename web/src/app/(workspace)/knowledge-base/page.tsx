import type { Metadata } from "next";
import { KnowledgeBaseView } from "@/components/KnowledgeBaseView";
import { PageHeader } from "@/components/PageHeader";

export const metadata: Metadata = {
  title: "Knowledge Base — NexaDocs",
};

export default function KnowledgeBasePage() {
  return (
    <div>
      <PageHeader
        icon="database"
        title="Knowledge Base"
        description="Browse indexed documents, inspect stored chunks, and verify processing status across your private workspace."
      />
      <KnowledgeBaseView />
    </div>
  );
}
