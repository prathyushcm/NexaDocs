import type { Metadata } from "next";
import Link from "next/link";
import { EmptyState } from "@/components/EmptyState";
import { Icon } from "@/components/Icons";
import { PageHeader } from "@/components/PageHeader";
import { StatusBadge } from "@/components/StatusBadge";
import { requirePageUser } from "@/lib/auth/server";
import { isEmbeddingServiceConfigured } from "@/lib/embeddings/service-client";
import { isGeminiConfigured } from "@/lib/llm/gemini";
import { formatFileSize } from "@/lib/storage/documents";

export const metadata: Metadata = {
  title: "Dashboard — NexaDocs",
};

export const dynamic = "force-dynamic";

export default async function DashboardPage() {
  const { supabase, user, profile } = await requirePageUser("/dashboard");

  const [docsResp, convsResp] = await Promise.all([
    supabase
      .from("documents")
      .select("id, file_name, file_type, file_size_bytes, status, num_chunks, created_at")
      .eq("user_id", user.id)
      .order("created_at", { ascending: false })
      .limit(50),
    supabase
      .from("chat_conversations")
      .select("id, title, updated_at")
      .eq("user_id", user.id)
      .order("updated_at", { ascending: false })
      .limit(5),
  ]);

  const docs = docsResp.data ?? [];
  const convs = convsResp.data ?? [];
  const readyDocs = docs.filter((d) => d.status === "ready").length;
  const totalChunks = docs.reduce((sum, d) => sum + Number(d.num_chunks ?? 0), 0);
  const firstName = profile.fullName.split(/\s+/)[0] || "there";

  const embedReady = isEmbeddingServiceConfigured();
  const geminiReady = isGeminiConfigured();

  return (
    <div className="space-y-6">
      <PageHeader
        icon="dashboard"
        title={`Welcome back, ${firstName}`}
        description="Your documents. Your knowledge. Intelligently connected."
      />

      <section aria-label="Workspace overview" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="nexa-card rounded-2xl p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-muted">Indexed Documents</span>
            <Icon name="documents" size={16} className="text-gold" />
          </div>
          <div className="mt-3 font-mono text-2xl font-bold text-foreground">{readyDocs}</div>
          <div className="mt-1 text-[11px] text-subtle">{docs.length} registered</div>
        </div>
        <div className="nexa-card rounded-2xl p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-muted">Indexed Chunks</span>
            <Icon name="layers" size={16} className="text-gold" />
          </div>
          <div className="mt-3 font-mono text-2xl font-bold text-foreground">{totalChunks}</div>
          <div className="mt-1 text-[11px] text-subtle">
            {profile.prefChunkSize} / {profile.prefChunkOverlap} chars
          </div>
        </div>
        <div className="nexa-card rounded-2xl p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-muted">LLM Service</span>
            <Icon name="chat" size={16} className="text-gold" />
          </div>
          <div className="mt-3 text-lg font-bold text-foreground">
            {geminiReady ? "Gemini Ready" : "Not Configured"}
          </div>
          <div className="mt-1 text-[11px] text-subtle">Google AI Studio Free Tier</div>
        </div>
        <div className="nexa-card rounded-2xl p-5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-muted">Embedding Service</span>
            <Icon name="database" size={16} className="text-gold" />
          </div>
          <div className="mt-3 text-lg font-bold text-foreground">
            {embedReady ? "Configured" : "Pending Host"}
          </div>
          <div className="mt-1 text-[11px] text-subtle">all-MiniLM-L6-v2 · 384-dim</div>
        </div>
      </section>

      <section aria-label="Quick actions" className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { href: "/documents", label: "Upload Documents", desc: "Add PDF or TXT files", icon: "upload" as const },
          { href: "/chat", label: "Chat Workspace", desc: "Ask grounded questions", icon: "chat" as const },
          { href: "/knowledge-base", label: "Knowledge Base", desc: "Inspect chunks & status", icon: "database" as const },
          { href: "/evaluation", label: "Evaluation", desc: "Run benchmark suite", icon: "evaluation" as const },
        ].map((action) => (
          <Link
            key={action.href}
            href={action.href}
            className="nexa-card group flex flex-col justify-between rounded-2xl p-4 transition-colors hover:border-gold/50"
          >
            <div className="flex items-center justify-between">
              <div className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-border-subtle bg-surface-elevated text-gold">
                <Icon name={action.icon} size={16} />
              </div>
              <Icon
                name="arrowRight"
                size={15}
                className="text-subtle transition-transform group-hover:translate-x-0.5 group-hover:text-gold"
              />
            </div>
            <div className="mt-3">
              <div className="text-sm font-semibold text-foreground">{action.label}</div>
              <div className="text-xs text-muted">{action.desc}</div>
            </div>
          </Link>
        ))}
      </section>

      <div className="grid gap-5 lg:grid-cols-2">
        <section className="space-y-3">
          <h2 className="text-sm font-semibold text-foreground">Recent Documents</h2>
          {docs.length === 0 ? (
            <EmptyState
              icon="documents"
              title="No documents yet"
              description="Upload your first PDF or TXT document to start querying your private knowledge base."
              action={
                <Link
                  href="/documents"
                  className="nexa-btn-primary inline-flex h-9 items-center rounded-lg px-4 text-xs font-semibold"
                >
                  Upload Documents
                </Link>
              }
            />
          ) : (
            <div className="nexa-card divide-y divide-border-subtle rounded-2xl">
              {docs.slice(0, 5).map((doc) => (
                <div
                  key={String(doc.id)}
                  className="flex items-center justify-between gap-3 px-4 py-3 text-xs"
                >
                  <div className="min-w-0">
                    <div className="truncate font-semibold text-foreground">
                      {String(doc.file_name)}
                    </div>
                    <div className="text-subtle">
                      {String(doc.file_type).toUpperCase()} ·{" "}
                      {formatFileSize(Number(doc.file_size_bytes ?? 0))} ·{" "}
                      {Number(doc.num_chunks ?? 0)} chunks
                    </div>
                  </div>
                  <StatusBadge
                    label={String(doc.status)}
                    tone={doc.status === "ready" ? "gold" : "muted"}
                  />
                </div>
              ))}
            </div>
          )}
        </section>

        <section className="space-y-3">
          <h2 className="text-sm font-semibold text-foreground">Recent Conversations</h2>
          {convs.length === 0 ? (
            <EmptyState
              icon="chat"
              title="No conversations yet"
              description="Start a conversation in Chat Workspace to ask source-cited questions."
              action={
                <Link
                  href="/chat"
                  className="nexa-btn-secondary inline-flex h-9 items-center rounded-lg px-4 text-xs font-semibold"
                >
                  Open Chat
                </Link>
              }
            />
          ) : (
            <div className="nexa-card divide-y divide-border-subtle rounded-2xl">
              {convs.map((conv) => (
                <Link
                  key={String(conv.id)}
                  href="/chat"
                  className="flex items-center justify-between gap-3 px-4 py-3 text-xs hover:bg-surface-elevated/60"
                >
                  <span className="truncate font-semibold text-foreground">
                    {String(conv.title)}
                  </span>
                  <span className="font-mono text-subtle">
                    {String(conv.updated_at ?? "").slice(0, 10)}
                  </span>
                </Link>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
