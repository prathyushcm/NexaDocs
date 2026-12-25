import type { Metadata } from "next";
import { DocumentsView } from "@/components/DocumentsView";
import { PageHeader } from "@/components/PageHeader";

export const metadata: Metadata = {
  title: "Documents — NexaDocs",
};

export default function DocumentsPage() {
  return (
    <div>
      <PageHeader
        icon="documents"
        title="Documents"
        description="Upload PDF and TXT files to private storage, monitor indexing status, re-index, download, or delete documents."
      />
      <DocumentsView />
    </div>
  );
}
