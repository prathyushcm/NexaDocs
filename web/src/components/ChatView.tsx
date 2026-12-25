"use client";

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import type { CitedSource, RetrievedChunkItem } from "@/lib/llm/prompt-templates";
import { EmptyState } from "./EmptyState";
import { Icon } from "./Icons";
import { StatusBadge } from "./StatusBadge";

interface ConversationRow {
  id: string;
  title: string;
  updated_at: string;
}

interface ChatMessageItem {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources_json?: CitedSource[];
  chunks_json?: RetrievedChunkItem[];
  llm_error?: string | null;
}

interface ReadyDocOption {
  id: string;
  fileName: string;
  status: string;
}

export function ChatView() {
  const [conversations, setConversations] = useState<ConversationRow[]>([]);
  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessageItem[]>([]);
  const [readyDocs, setReadyDocs] = useState<ReadyDocOption[]>([]);
  const [filterDocIds, setFilterDocIds] = useState<string[]>([]);
  const [draft, setDraft] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expandedChunkKey, setExpandedChunkKey] = useState<string | null>(null);
  const streamAbortRef = useRef<AbortController | null>(null);

  const loadConversations = useCallback(async () => {
    try {
      const res = await fetch("/api/chat/conversations", { cache: "no-store" });
      if (!res.ok) return;
      const data = (await res.json()) as { conversations?: ConversationRow[] };
      setConversations(data.conversations ?? []);
    } catch {
      // non-fatal
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    void fetch("/api/chat/conversations", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d: { conversations?: ConversationRow[] } | null) => {
        if (!cancelled && d?.conversations) setConversations(d.conversations);
      })
      .catch(() => {});
    void fetch("/api/documents", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d: { documents?: ReadyDocOption[] } | null) => {
        if (!cancelled && d?.documents) {
          setReadyDocs(d.documents.filter((doc) => doc.status === "ready"));
        }
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  async function selectConversation(convId: string) {
    setActiveConvId(convId);
    setError(null);
    try {
      const res = await fetch(`/api/chat/conversations/${convId}`, {
        cache: "no-store",
      });
      const data = (await res.json()) as {
        messages?: ChatMessageItem[];
        error?: string;
      };
      if (!res.ok) throw new Error(data.error ?? "Failed to load conversation.");
      setMessages(data.messages ?? []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load messages.");
    }
  }

  function startNewConversation() {
    setActiveConvId(null);
    setMessages([]);
    setDraft("");
    setError(null);
  }

  async function deleteConversation(convId: string) {
    setError(null);
    const res = await fetch(`/api/chat/conversations/${convId}`, {
      method: "DELETE",
    });
    if (res.ok) {
      if (activeConvId === convId) {
        startNewConversation();
      }
      await loadConversations();
    } else {
      setError("Could not delete conversation.");
    }
  }

  function toggleFilterDoc(docId: string) {
    setFilterDocIds((prev) =>
      prev.includes(docId) ? prev.filter((id) => id !== docId) : [...prev, docId],
    );
  }

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const question = draft.trim();
    if (!question || streaming) return;

    setDraft("");
    setError(null);
    setStreaming(true);
    const controller = new AbortController();
    streamAbortRef.current = controller;

    const userMsgId = `tmp-u-${Date.now()}`;
    const assistantMsgId = `tmp-a-${Date.now()}`;
    setMessages((prev) => [
      ...prev,
      { id: userMsgId, role: "user", content: question },
      { id: assistantMsgId, role: "assistant", content: "", sources_json: [], chunks_json: [] },
    ]);

    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          question,
          conversationId: activeConvId ?? undefined,
          filterDocumentIds: filterDocIds.length > 0 ? filterDocIds : undefined,
        }),
        signal: controller.signal,
      });

      if (!res.ok || !res.body) {
        const data = (await res.json().catch(() => ({}))) as { error?: string };
        throw new Error(data.error ?? "Chat request failed.");
      }

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() ?? "";

        for (const line of lines) {
          if (!line.trim()) continue;
          const event = JSON.parse(line) as {
            type: string;
            conversationId?: string;
            sources?: CitedSource[];
            chunks?: RetrievedChunkItem[];
            text?: string;
            message?: string;
          };
          if (event.type === "meta" && event.conversationId) {
            setActiveConvId(event.conversationId);
          } else if (event.type === "sources") {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? {
                      ...m,
                      sources_json: event.sources ?? [],
                      chunks_json: event.chunks ?? [],
                    }
                  : m,
              ),
            );
          } else if (event.type === "token" && event.text) {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? { ...m, content: `${m.content}${event.text}` }
                  : m,
              ),
            );
          } else if (event.type === "error" && event.message) {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantMsgId
                  ? { ...m, content: event.message ?? "Request failed.", llm_error: event.message }
                  : m,
              ),
            );
          }
        }
      }

      await loadConversations();
    } catch (err) {
      if (err instanceof Error && err.name === "AbortError") {
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId && !m.content
              ? { ...m, content: "Generation stopped." }
              : m,
          ),
        );
      } else {
        const msg = err instanceof Error ? err.message : "Could not send message.";
        setError(msg);
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantMsgId && !m.content ? { ...m, content: msg } : m,
          ),
        );
      }
    } finally {
      streamAbortRef.current = null;
      setStreaming(false);
    }
  }

  return (
    <div className="grid gap-5 lg:grid-cols-[270px_1fr]">
      {/* Conversation Sidebar */}
      <aside className="nexa-card flex flex-col rounded-2xl p-4">
        <button
          type="button"
          onClick={startNewConversation}
          className="nexa-btn-primary inline-flex h-10 w-full items-center justify-center gap-2 rounded-xl text-xs font-semibold"
        >
          <Icon name="plus" size={14} />
          New Conversation
        </button>

        <div className="mt-4 text-[11px] font-semibold uppercase tracking-wider text-subtle">
          History ({conversations.length})
        </div>
        <div className="mt-2 max-h-[420px] space-y-1.5 overflow-y-auto">
          {conversations.length === 0 ? (
            <p className="px-2 py-3 text-xs text-subtle">
              No saved conversations yet.
            </p>
          ) : (
            conversations.map((conv) => {
              const isActive = conv.id === activeConvId;
              return (
                <div
                  key={conv.id}
                  className={`flex items-center justify-between gap-1 rounded-xl border px-2.5 py-2 transition-colors ${
                    isActive
                      ? "border-gold/40 bg-gold-soft"
                      : "border-transparent hover:bg-surface-elevated"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => void selectConversation(conv.id)}
                    className="min-w-0 flex-1 text-left"
                  >
                    <div className="truncate text-xs font-semibold text-foreground">
                      {conv.title}
                    </div>
                  </button>
                  <button
                    type="button"
                    onClick={() => void deleteConversation(conv.id)}
                    aria-label={`Delete ${conv.title}`}
                    className="rounded p-1 text-subtle hover:text-gold"
                  >
                    <Icon name="close" size={13} />
                  </button>
                </div>
              );
            })
          )}
        </div>
      </aside>

      {/* Main Thread */}
      <section className="nexa-card flex min-h-[540px] flex-col rounded-2xl">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border-subtle px-5 py-3.5">
          <div className="flex items-center gap-2.5">
            <Icon name="chat" size={16} className="text-gold" />
            <span className="text-sm font-semibold text-foreground">
              Document Q&amp;A
            </span>
          </div>
          {readyDocs.length > 0 ? (
            <span className="text-[11px] text-muted">
              Searching {filterDocIds.length === 0 ? "all" : filterDocIds.length} ready doc(s)
            </span>
          ) : null}
        </div>

        {readyDocs.length > 0 ? (
          <div className="flex flex-wrap items-center gap-1.5 border-b border-border-subtle px-5 py-2.5">
            <span className="mr-1 text-[11px] font-semibold uppercase tracking-wider text-subtle">
              Filter:
            </span>
            {readyDocs.map((d) => {
              const selected = filterDocIds.includes(d.id);
              return (
                <button
                  key={d.id}
                  type="button"
                  onClick={() => toggleFilterDoc(d.id)}
                  className={`rounded-full border px-2.5 py-0.5 text-[11px] transition-colors ${
                    selected
                      ? "border-gold bg-gold-soft text-gold"
                      : "border-border-subtle bg-surface-elevated text-muted hover:text-foreground"
                  }`}
                >
                  {d.fileName}
                </button>
              );
            })}
          </div>
        ) : null}

        <div className="flex-1 space-y-5 overflow-y-auto p-5">
          {error ? (
            <div role="alert" className="rounded-xl border border-gold/50 bg-gold-soft px-3.5 py-2.5 text-xs text-foreground">
              {error}
            </div>
          ) : null}

          {messages.length === 0 ? (
            <EmptyState
              icon="chat"
              title="Ask a question about your documents"
              description="Answers are grounded in passages retrieved from your private Supabase pgvector index and cite source filenames, page numbers, and similarity scores."
            />
          ) : (
            messages.map((msg) =>
              msg.role === "user" ? (
                <div key={msg.id} className="flex justify-end">
                  <div className="max-w-[82%] rounded-2xl rounded-tr-sm border border-gold/30 bg-gold-soft px-4 py-3 text-sm text-foreground">
                    {msg.content}
                  </div>
                </div>
              ) : (
                <div key={msg.id} className="max-w-[92%] space-y-3">
                  <div className="flex items-center gap-2 text-xs font-semibold text-foreground">
                    <span className="inline-flex h-6 w-6 items-center justify-center rounded-md bg-gold text-[10px] font-bold text-[#101010]">
                      N
                    </span>
                    <span>NexaDocs Assistant</span>
                    {streaming && !msg.content ? (
                      <StatusBadge label="Retrieving…" tone="muted" />
                    ) : null}
                  </div>
                  <div className="whitespace-pre-wrap rounded-2xl rounded-tl-sm border border-border-subtle bg-surface-elevated p-4 text-sm leading-relaxed text-foreground">
                    {msg.content || (streaming ? "Thinking…" : "")}
                  </div>

                  {msg.sources_json && msg.sources_json.length > 0 ? (
                    <div className="space-y-2">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-[11px] font-semibold uppercase tracking-wider text-subtle">
                          Sources
                        </span>
                        {msg.sources_json.map((src, i) => (
                          <StatusBadge
                            key={`${msg.id}-src-${i}`}
                            label={`${src.document_name}${src.page_number !== null ? ` · p.${src.page_number}` : ""} · ${src.best_score.toFixed(2)}`}
                            tone="gold"
                          />
                        ))}
                      </div>

                      {msg.chunks_json && msg.chunks_json.length > 0 ? (
                        <div className="space-y-1.5">
                          {msg.chunks_json.map((ch, idx) => {
                            const key = `${msg.id}-${ch.chunkCode || idx}`;
                            const open = expandedChunkKey === key;
                            return (
                              <div
                                key={key}
                                className="rounded-xl border border-border-subtle bg-surface-input"
                              >
                                <button
                                  type="button"
                                  onClick={() =>
                                    setExpandedChunkKey(open ? null : key)
                                  }
                                  className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-[11px] text-muted hover:text-foreground"
                                >
                                  <span className="truncate font-mono">
                                    {ch.sourceLocation || ch.documentName} · sim{" "}
                                    {Number(ch.score ?? 0).toFixed(3)}
                                  </span>
                                  <Icon
                                    name="chevronDown"
                                    size={13}
                                    className={open ? "rotate-180" : ""}
                                  />
                                </button>
                                {open ? (
                                  <div className="border-t border-border-subtle px-3 py-2.5 text-xs leading-relaxed text-muted">
                                    {ch.text}
                                  </div>
                                ) : null}
                              </div>
                            );
                          })}
                        </div>
                      ) : null}
                    </div>
                  ) : null}
                </div>
              ),
            )
          )}
        </div>

        <form onSubmit={handleSubmit} className="border-t border-border-subtle p-4">
          <div className="flex items-end gap-2.5">
            <textarea
              rows={2}
              value={draft}
              disabled={streaming}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter" && !e.shiftKey) {
                  e.preventDefault();
                  e.currentTarget.form?.requestSubmit();
                }
              }}
              placeholder="Ask a question about your indexed documents…"
              aria-label="Question input"
              className="flex-1 resize-none rounded-xl border border-border-strong bg-surface-input px-3.5 py-2.5 text-sm text-foreground placeholder:text-subtle focus:border-gold focus:outline-none disabled:opacity-60"
            />
            {streaming ? (
              <button
                type="button"
                onClick={() => streamAbortRef.current?.abort()}
                aria-label="Stop generating"
                className="nexa-btn-secondary inline-flex h-11 shrink-0 items-center justify-center rounded-xl px-4 text-xs font-semibold"
              >
                Stop
              </button>
            ) : (
              <button
                type="submit"
                disabled={!draft.trim()}
                aria-label="Send message"
                className="nexa-btn-primary inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-xl disabled:opacity-60"
              >
                <Icon name="send" size={16} />
              </button>
            )}
          </div>
        </form>
      </section>
    </div>
  );
}
