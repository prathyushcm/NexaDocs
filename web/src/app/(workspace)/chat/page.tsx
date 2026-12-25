import type { Metadata } from "next";
import { ChatView } from "@/components/ChatView";
import { PageHeader } from "@/components/PageHeader";

export const metadata: Metadata = {
  title: "Chat — NexaDocs",
};

export default function ChatPage() {
  return (
    <div>
      <PageHeader
        icon="chat"
        title="Chat Workspace"
        description="Ask natural-language questions against your indexed documents with streaming answers and verifiable citations."
      />
      <ChatView />
    </div>
  );
}
