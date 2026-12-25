"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type DragEvent } from "react";
import { createSupabaseBrowserClient } from "@/lib/supabase/client";
import { EmptyState } from "./EmptyState";
import { Icon } from "./Icons";
import { CardSkeleton } from "./Skeleton";
import { StatusBadge, type BadgeTone } from "./StatusBadge";

export interface DocumentListItem {
  id: string;
  fileName: string;
  fileType: string;
  fileSizeBytes: number;
  fileSizeDisplay: string;
  status: string;
  numPages: number;
  numChunks: number;
  errorMessage: string | null;
  createdAt: string;
  updatedAt: string;
}

const STATUS_TONE: Record<string, BadgeTone> = {
  ready: "gold",
  processing: "warning",
  uploaded: "neutral",
  failed: "muted",
};

export function DocumentsView() {
  const [docs, setDocs] = useState<DocumentListItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [fileType, setFileType] = useState<"all" | "pdf" | "txt">("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [dragging, setDragging] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadStage, setUploadStage] = useState<string>("");
  const [uploadPercent, setUploadPercent] = useState(0);
  const [samplesBusy, setSamplesBusy] = useState(false);
  const [samplesAvailable, setSamplesAvailable] = useState<boolean | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const inputRef = useRef<HTMLInputElement | null>(null);

  const loadDocuments = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch("/api/documents", { cache: "no-store" });
      const data = (await res.json()) as { documents?: DocumentListItem[]; error?: string };
      if (!res.ok) throw new Error(data.error ?? "Failed to load documents.");
      setDocs(data.documents ?? []);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load documents.");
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
        if (!res.ok) throw new Error(data.error ?? "Failed to load documents.");
        setDocs(data.documents ?? []);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Could not load documents.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    void fetch("/api/documents/samples", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((d: { available?: boolean } | null) => {
        if (!cancelled && typeof d?.available === "boolean") {
          setSamplesAvailable(d.available);
        }
      })
      .catch(() => {
        if (!cancelled) setSamplesAvailable(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function processUploadedFiles(fileList: FileList | File[]) {
    const files = Array.from(fileList);
    if (files.length === 0) return;

    setUploading(true);
    setError(null);
    setNotice(null);
    const controller = new AbortController();
    abortRef.current = controller;

    const supabase = createSupabaseBrowserClient();
    const bucket =
      (process.env.NEXT_PUBLIC_SUPABASE_STORAGE_BUCKET ?? "").trim() || "nexadocs-files";

    let succeeded = 0;
    const errors: string[] = [];

    for (let i = 0; i < files.length; i++) {
      if (controller.signal.aborted) {
        errors.push("Upload cancelled.");
        break;
      }
      const file = files[i];
      const lowerName = file.name.toLowerCase();
      if (!lowerName.endsWith(".pdf") && !lowerName.endsWith(".txt")) {
        errors.push(`${file.name}: Unsupported file type. Allowed: .pdf, .txt.`);
        continue;
      }
      if (file.size <= 0) {
        errors.push(`${file.name}: File is empty (0 bytes).`);
        continue;
      }
      if (file.size > 50 * 1024 * 1024) {
        errors.push(`${file.name}: Exceeds the 50 MB file size limit.`);
        continue;
      }

      setUploadStage(`Requesting upload URL for ${file.name} (${i + 1}/${files.length})…`);
      setUploadPercent(Math.round(((i + 0.1) / files.length) * 100));

      let createdDocId: string | null = null;
      let startedProcessing = false;
      try {
        // 1. Register metadata & receive signed upload URL (bypasses Vercel 4.5 MB limit)
        const initRes = await fetch("/api/documents/upload-url", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ fileName: file.name, fileSizeBytes: file.size }),
          signal: controller.signal,
        });
        const initData = (await initRes.json()) as {
          documentId?: string;
          storagePath?: string;
          token?: string;
          error?: string;
        };
        if (!initRes.ok || !initData.documentId || !initData.storagePath || !initData.token) {
          throw new Error(initData.error ?? `Could not initialize upload for ${file.name}.`);
        }
        createdDocId = initData.documentId;

        // 2. Upload file directly to private Supabase Storage bucket
        setUploadStage(`Uploading ${file.name} to private storage…`);
        setUploadPercent(Math.round(((i + 0.4) / files.length) * 100));
        const { error: stErr } = await supabase.storage
          .from(bucket)
          .uploadToSignedUrl(initData.storagePath, initData.token, file, {
            contentType:
              lowerName.endsWith(".pdf") ? "application/pdf" : "text/plain",
          });
        if (stErr) {
          await fetch(`/api/documents/${initData.documentId}`, { method: "DELETE" }).catch(() => {});
          createdDocId = null;
          throw new Error(`Storage upload failed for ${file.name}.`);
        }
        if (controller.signal.aborted) {
          await fetch(`/api/documents/${initData.documentId}`, { method: "DELETE" }).catch(() => {});
          createdDocId = null;
          errors.push("Upload cancelled.");
          break;
        }

        // 3. Trigger extraction, chunking, embedding, and pgvector indexing
        startedProcessing = true;
        setUploadStage(`Processing & indexing ${file.name}…`);
        setUploadPercent(Math.round(((i + 0.75) / files.length) * 100));
        const procRes = await fetch(`/api/documents/${initData.documentId}/process`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ reindex: false }),
          signal: controller.signal,
        });
        const procData = (await procRes.json()) as { error?: string; numChunks?: number };
        if (!procRes.ok) {
          errors.push(`${file.name}: ${procData.error ?? "Uploaded, but processing failed."}`);
        } else {
          succeeded += 1;
        }
      } catch (err) {
        if (err instanceof Error && err.name === "AbortError") {
          if (createdDocId && !startedProcessing) {
            await fetch(`/api/documents/${createdDocId}`, { method: "DELETE" }).catch(() => {});
          }
          errors.push("Upload cancelled.");
          break;
        }
        errors.push(`${file.name}: ${err instanceof Error ? err.message : "Upload failed."}`);
      }
    }

    setUploadPercent(100);
    setUploadStage("");
    setUploading(false);
    abortRef.current = null;
    if (succeeded > 0) {
      setNotice(`Processed and indexed ${succeeded} document(s).`);
    }
    if (errors.length > 0) {
      setError(errors.join(" "));
    }
    await loadDocuments();
  }

  function handleDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setDragging(false);
    if (e.dataTransfer.files?.length) {
      void processUploadedFiles(e.dataTransfer.files);
    }
  }

  async function handleReindex(id: string) {
    setBusyId(id);
    setError(null);
    setNotice(null);
    try {
      const res = await fetch(`/api/documents/${id}/process`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reindex: true }),
      });
      const data = (await res.json()) as { error?: string; numChunks?: number };
      if (!res.ok) throw new Error(data.error ?? "Re-indexing failed.");
      setNotice(`Re-indexed ${data.numChunks ?? 0} chunk(s).`);
      await loadDocuments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Re-indexing failed.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleDownload(id: string) {
    setBusyId(id);
    setError(null);
    try {
      const res = await fetch(`/api/documents/${id}/download`);
      const data = (await res.json()) as { url?: string; error?: string };
      if (!res.ok || !data.url) throw new Error(data.error ?? "Could not generate download link.");
      window.open(data.url, "_blank", "noopener,noreferrer");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Download failed.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleDelete(id: string) {
    setBusyId(id);
    setError(null);
    setNotice(null);
    try {
      const res = await fetch(`/api/documents/${id}`, { method: "DELETE" });
      const data = (await res.json()) as { error?: string };
      if (!res.ok) throw new Error(data.error ?? "Delete failed.");
      setConfirmDeleteId(null);
      setNotice("Document removed from private storage and database.");
      await loadDocuments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleAddSamples() {
    setSamplesBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await fetch("/api/documents/samples", { method: "POST" });
      const data = (await res.json()) as {
        created?: { id: string }[];
        skipped?: number;
        error?: string;
      };
      if (!res.ok) throw new Error(data.error ?? "Could not import starter documents.");
      const count = data.created?.length ?? 0;
      setNotice(
        `Added ${count} starter document(s)${data.skipped ? `, skipped ${data.skipped} duplicate(s)` : ""}. Click Index to process them.`,
      );
      await loadDocuments();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load starter corpus.");
    } finally {
      setSamplesBusy(false);
    }
  }

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return docs.filter(
      (doc) =>
        (!q || doc.fileName.toLowerCase().includes(q) || doc.id.toLowerCase().includes(q)) &&
        (fileType === "all" || doc.fileType === fileType) &&
        (statusFilter === "all" || doc.status === statusFilter),
    );
  }, [docs, query, fileType, statusFilter]);

  return (
    <div className="space-y-6">
      {error ? (
        <div role="alert" className="flex items-start gap-2.5 rounded-xl border border-gold/60 border-l-4 border-l-gold bg-gold-soft px-4 py-3 text-xs text-foreground">
          <Icon name="alert" size={16} className="mt-0.5 shrink-0 text-gold" />
          <span><strong className="font-semibold">Error:</strong> {error}</span>
        </div>
      ) : null}
      {notice ? (
        <div role="status" className="flex items-start gap-2.5 rounded-xl border border-border-strong border-l-4 border-l-gold bg-surface-elevated px-4 py-3 text-xs text-foreground">
          <Icon name="check" size={16} className="mt-0.5 shrink-0 text-gold" />
          <span>{notice}</span>
        </div>
      ) : null}

      {/* Drag-and-drop direct signed upload zone */}
      <section className="nexa-card rounded-2xl p-6">
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={handleDrop}
          className={`flex flex-col items-center justify-center rounded-xl border border-dashed px-6 py-10 text-center transition-colors ${
            dragging
              ? "border-gold bg-gold-soft"
              : "border-gold/50 bg-surface-elevated/60 hover:border-gold"
          }`}
        >
          <div className="mb-3 inline-flex h-12 w-12 items-center justify-center rounded-full border border-gold/40 bg-gold-soft text-gold">
            <Icon name="upload" size={22} />
          </div>
          <h2 className="text-base font-semibold text-foreground">
            Drag &amp; drop PDF or TXT files here
          </h2>
          <p className="mt-1.5 max-w-md text-xs leading-relaxed text-muted">
            Direct encrypted upload to private Supabase Storage (`nexadocs-files`, up to 50 MB each).
          </p>

          <input
            ref={inputRef}
            type="file"
            multiple
            accept=".pdf,.txt,application/pdf,text/plain"
            className="hidden"
            onChange={(e) => {
              if (e.target.files?.length) {
                void processUploadedFiles(e.target.files);
              }
              e.target.value = "";
            }}
          />

          <div className="mt-4 flex flex-wrap items-center justify-center gap-2.5">
            <button
              type="button"
              disabled={uploading}
              onClick={() => inputRef.current?.click()}
              className="nexa-btn-primary inline-flex h-10 items-center gap-2 rounded-xl px-5 text-xs font-semibold disabled:opacity-60"
            >
              <Icon name="plus" size={14} />
              {uploading ? "Uploading…" : "Browse Files"}
            </button>
            {samplesAvailable === true ? (
              <button
                type="button"
                disabled={samplesBusy || uploading}
                onClick={() => void handleAddSamples()}
                className="nexa-btn-secondary inline-flex h-10 items-center rounded-xl px-4 text-xs font-semibold disabled:opacity-60"
              >
                {samplesBusy ? "Importing…" : "Load Sample Corpus"}
              </button>
            ) : null}
            {uploading ? (
              <button
                type="button"
                onClick={() => abortRef.current?.abort()}
                className="nexa-btn-secondary inline-flex h-10 items-center rounded-xl px-4 text-xs font-semibold"
              >
                Cancel
              </button>
            ) : null}
          </div>

          {uploading ? (
            <div className="mt-5 w-full max-w-md">
              <div className="mb-1.5 text-xs text-muted">{uploadStage}</div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-surface">
                <div
                  className="h-full bg-gold transition-all"
                  style={{ width: `${uploadPercent}%` }}
                />
              </div>
            </div>
          ) : null}
        </div>
      </section>

      {/* Filters */}
      <section className="flex flex-col gap-3 sm:flex-row sm:items-center">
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
            placeholder="Search filenames…"
            aria-label="Search documents"
            className="h-10 w-full rounded-xl border border-border-strong bg-surface-input pr-3.5 pl-10 text-sm text-foreground placeholder:text-subtle focus:border-gold focus:outline-none"
          />
        </div>
        <div className="flex gap-2">
          <select
            value={fileType}
            onChange={(e) => setFileType(e.target.value as "all" | "pdf" | "txt")}
            aria-label="Filter by file type"
            className="h-10 rounded-xl border border-border-strong bg-surface-input px-3 text-sm text-foreground focus:border-gold focus:outline-none"
          >
            <option value="all">All types</option>
            <option value="pdf">PDF</option>
            <option value="txt">TXT</option>
          </select>
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            aria-label="Filter by status"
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
            onClick={() => void loadDocuments()}
            className="nexa-btn-secondary inline-flex h-10 items-center rounded-xl px-3.5 text-xs font-semibold"
          >
            Refresh
          </button>
        </div>
      </section>

      {loading ? (
        <CardSkeleton rows={5} />
      ) : filtered.length === 0 ? (
        <EmptyState
          icon="documents"
          title={docs.length === 0 ? "No documents yet" : "No matching documents"}
          description={
            docs.length === 0
              ? "Upload a PDF or TXT document above or load the 6 starter AI/ML files."
              : "Adjust your search or filters to see your documents."
          }
        />
      ) : (
        <div className="nexa-card overflow-x-auto rounded-2xl">
          <table className="w-full min-w-[740px] border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-border-subtle text-[11px] font-semibold uppercase tracking-wider text-subtle">
                <th className="px-5 py-3.5">Document</th>
                <th className="px-3 py-3.5">Type</th>
                <th className="px-3 py-3.5">Size</th>
                <th className="px-3 py-3.5">Pages / Chunks</th>
                <th className="px-3 py-3.5">Status</th>
                <th className="px-5 py-3.5 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border-subtle">
              {filtered.map((doc) => (
                <tr key={doc.id} className="hover:bg-surface-elevated/50">
                  <td className="px-5 py-3.5">
                    <div className="font-medium text-foreground">{doc.fileName}</div>
                    {doc.errorMessage ? (
                      <div className="mt-1 max-w-xs text-[11px] text-gold">
                        {doc.errorMessage}
                      </div>
                    ) : null}
                  </td>
                  <td className="px-3 py-3.5">
                    <StatusBadge label={doc.fileType.toUpperCase()} tone="neutral" />
                  </td>
                  <td className="px-3 py-3.5 font-mono text-xs text-muted">
                    {doc.fileSizeDisplay}
                  </td>
                  <td className="px-3 py-3.5 font-mono text-xs text-muted">
                    {doc.numPages} / {doc.numChunks}
                  </td>
                  <td className="px-3 py-3.5">
                    <StatusBadge
                      label={doc.status}
                      tone={STATUS_TONE[doc.status] ?? "neutral"}
                    />
                  </td>
                  <td className="px-5 py-3.5">
                    <div className="flex items-center justify-end gap-2">
                      <button
                        type="button"
                        disabled={busyId === doc.id}
                        onClick={() => void handleReindex(doc.id)}
                        className="nexa-btn-secondary h-8 rounded-lg px-2.5 text-[11px] font-semibold disabled:opacity-60"
                      >
                        {doc.status === "ready" ? "Re-index" : "Index"}
                      </button>
                      <button
                        type="button"
                        disabled={busyId === doc.id}
                        onClick={() => void handleDownload(doc.id)}
                        className="nexa-btn-secondary h-8 rounded-lg px-2.5 text-[11px] font-semibold disabled:opacity-60"
                      >
                        Download
                      </button>
                      {confirmDeleteId === doc.id ? (
                        <>
                          <button
                            type="button"
                            disabled={busyId === doc.id}
                            onClick={() => void handleDelete(doc.id)}
                            className="nexa-btn-primary h-8 rounded-lg px-2.5 text-[11px] font-semibold"
                          >
                            Confirm
                          </button>
                          <button
                            type="button"
                            onClick={() => setConfirmDeleteId(null)}
                            className="nexa-btn-secondary h-8 rounded-lg px-2.5 text-[11px] font-semibold"
                          >
                            Cancel
                          </button>
                        </>
                      ) : (
                        <button
                          type="button"
                          onClick={() => setConfirmDeleteId(doc.id)}
                          className="nexa-btn-secondary h-8 rounded-lg px-2.5 text-[11px] font-semibold"
                        >
                          Delete
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
