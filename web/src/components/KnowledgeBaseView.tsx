"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import type { DocumentListItem } from "./DocumentsView";
import { EmptyState } from "./EmptyState";
import { Icon } from "./Icons";
import { CardSkeleton } from "./Skeleton";
import { StatusBadge } from "./StatusBadge";

interface ChunkRow {
  id: string;
  chunk_code: string;
  chunk_index: number;
  page_number: number | null;
  source_location: string | null;
  content: string;
}

export function KnowledgeBaseView() {
  const [docs, setDocs] = useState<DocumentListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [chunksByDoc, setChunksByDoc] = useState<Record<string, ChunkRow[]>>({});
  const [chunkErrorByDoc, setChunkErrorByDoc] = useState<Record<string, string>>({});

  const loadDocs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch("/api/documents", { cache: "no-store" });
      const data = (await res.json()) as { documents?: DocumentListItem[]; error?: string };
      if (!res.ok) throw new Error(data.error ?? "Failed to load knowledge base.");
      setDocs(data.documents ?? []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load knowledge base.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    void fetch("/api/documents", { cache: "no-store" })
      .then(async (res) => {
        const data = (await res.json()) as {
          documents?: DocumentListItem[];
          error?: string;
        };
        if (cancelled) return;
        if (!res.ok) throw new Error(data.error ?? "Failed to load knowledge base.");
        setDocs(data.documents ?? []);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(
            err instanceof Error ? err.message : "Could not load knowledge base.",
          );
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function toggleExpand(docId: string) {
    if (expandedId === docId) {
      setExpandedId(null);
      return;
    }
    setExpandedId(docId);
    if (chunksByDoc[docId]) return;
    setChunkErrorByDoc((prev) => {
      if (!prev[docId]) return prev;
      const copy = { ...prev };
      delete copy[docId];
      return copy;
    });
    try {
      const res = await fetch(`/api/documents/${docId}`, { cache: "no-store" });
      if (!res.ok) {
        const errData = (await res.json().catch(() => ({}))) as { error?: string };
        setChunkErrorByDoc((prev) => ({
          ...prev,
          [docId]: errData.error ?? "Could not load stored chunks for this document.",
        }));
        return;
      }
      const data = (await res.json()) as { chunks?: ChunkRow[] };
      setChunksByDoc((prev) => ({ ...prev, [docId]: data.chunks ?? [] }));
    } catch {
      setChunkErrorByDoc((prev) => ({
        ...prev,
        [docId]: "Network error while loading chunks.",
      }));
    }
  }

  const readyCount = docs.filter((d) => d.status === "ready").length;
  const totalChunks = docs.reduce((sum, d) => sum + (d.numChunks ?? 0), 0);
  const failedCount = docs.filter((d) => d.status === "failed").length;

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return docs.filter(
      (doc) =>
        (!q || doc.fileName.toLowerCase().includes(q)) &&
        (statusFilter === "all" || doc.status === statusFilter),
    );
  }, [docs, query, statusFilter]);

  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-3">
        <div className="nexa-card rounded-2xl p-5">
          <div className="text-xs font-medium text-muted">Indexed Documents</div>
          <div className="mt-2 font-mono text-2xl font-bold text-foreground">
            {loading ? "—" : readyCount}
          </div>
          <div className="mt-1 text-[11px] text-subtle">
            {docs.length} registered total
          </div>
        </div>
        <div className="nexa-card rounded-2xl p-5">
          <div className="text-xs font-medium text-muted">Stored Chunks</div>
          <div className="mt-2 font-mono text-2xl font-bold text-foreground">
            {loading ? "—" : totalChunks}
          </div>
          <div className="mt-1 text-[11px] text-subtle">
            Supabase pgvector (384-dim)
          </div>
        </div>
        <div className="nexa-card rounded-2xl p-5">
          <div className="text-xs font-medium text-muted">Failed Documents</div>
          <div className="mt-2 font-mono text-2xl font-bold text-foreground">
            {loading ? "—" : failedCount}
          </div>
          <div className="mt-1 text-[11px] text-subtle">
            {failedCount === 0 ? "All healthy" : "Review error details below"}
          </div>
        </div>
      </div>

      {error ? (
        <div role="alert" className="rounded-xl border border-gold/50 bg-gold-soft px-4 py-3 text-xs text-foreground">
          {error}
        </div>
      ) : null}

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
        <div className="relative flex-1">
          <Icon
            name="search"
            size={15}
            className="pointer-events-none absolute top-1/2 left-3.5 -translate-y-1/2 text-subtle"
          />
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search indexed documents…"
            aria-label="Search knowledge base"
            className="h-10 w-full rounded-xl border border-border-strong bg-surface-input pr-3.5 pl-10 text-sm text-foreground placeholder:text-subtle focus:border-gold focus:outline-none"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          aria-label="Filter by processing status"
          className="h-10 rounded-xl border border-border-strong bg-surface-input px-3 text-sm text-foreground focus:border-gold focus:outline-none"
        >
          <option value="all">All statuses</option>
          <option value="ready">Ready</option>
          <option value="processing">Processing</option>
          <option value="uploaded">Uploaded</option>
          <option value="failed">Failed</option>
        </select>
        <button
          type="button"
          onClick={() => void loadDocs()}
          className="nexa-btn-secondary h-10 rounded-xl px-4 text-xs font-semibold"
        >
          Refresh
        </button>
      </div>

      {loading ? (
        <CardSkeleton rows={4} />
      ) : filtered.length === 0 ? (
        <EmptyState
          icon="database"
          title="No indexed documents found"
          description="Upload and index documents on the Documents page to inspect chunks here."
        />
      ) : (
        <div className="space-y-3">
          {filtered.map((doc) => {
            const open = expandedId === doc.id;
            const chunks = chunksByDoc[doc.id] ?? [];
            return (
              <div key={doc.id} className="nexa-card rounded-2xl">
                <button
                  type="button"
                  onClick={() => void toggleExpand(doc.id)}
                  aria-expanded={open}
                  className="flex w-full flex-wrap items-center justify-between gap-3 px-5 py-4 text-left"
                >
                  <div className="flex min-w-0 items-center gap-3">
                    <Icon name="file" size={17} className="text-gold" />
                    <div className="min-w-0">
                      <div className="truncate text-sm font-semibold text-foreground">
                        {doc.fileName}
                      </div>
                      <div className="mt-0.5 text-xs text-subtle">
                        {doc.fileType.toUpperCase()} · {doc.fileSizeDisplay} ·{" "}
                        {doc.numPages} page(s) · {doc.numChunks} chunk(s)
                      </div>
                    </div>
                  </div>
                  <div className="flex items-center gap-2.5">
                    <StatusBadge
                      label={doc.status}
                      tone={doc.status === "ready" ? "gold" : "muted"}
                    />
                    <Icon
                      name="chevronDown"
                      size={16}
                      className={`text-muted transition-transform ${open ? "rotate-180" : ""}`}
                    />
                  </div>
                </button>

                {open ? (
                  <div className="border-t border-border-subtle px-5 py-4 space-y-2.5">
                    {doc.errorMessage ? (
                      <div className="text-xs text-gold">{doc.errorMessage}</div>
                    ) : null}
                    {chunkErrorByDoc[doc.id] ? (
                      <div role="alert" className="text-xs text-gold">
                        Error: {chunkErrorByDoc[doc.id]}
                      </div>
                    ) : chunks.length === 0 ? (
                      <p className="text-xs text-muted">
                        No stored chunks returned for this document yet.
                      </p>
                    ) : (
                      chunks.slice(0, 6).map((ch) => (
                        <div
                          key={ch.id}
                          className="rounded-xl border border-l-2 border-border-subtle border-l-gold bg-surface-input p-3.5 text-xs leading-relaxed text-muted"
                        >
                          <div className="mb-1 font-mono text-[11px] font-semibold text-gold">
                            {ch.chunk_code}
                            {ch.page_number !== null ? ` · Page ${ch.page_number}` : ""}
                          </div>
                          {ch.content}
                        </div>
                      ))
                    )}
                  </div>
                ) : null}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
