/**
 * Public placeholder types aligned with the existing NexaDocs Supabase schema.
 * No database schema changes are made during migration.
 */

export type DocumentStatus = "uploaded" | "processing" | "ready" | "failed";

export type ProcessingStage =
  | "queued"
  | "validating"
  | "uploading"
  | "extracting"
  | "chunking"
  | "embedding"
  | "indexing"
  | "ready"
  | "failed"
  | "duplicate";

export interface DocumentSummary {
  id: string;
  userId: string;
  fileName: string;
  fileType: "pdf" | "txt";
  fileSizeBytes: number;
  status: DocumentStatus;
  numPages: number;
  numChunks: number;
  createdAt: string;
  updatedAt: string;
}
