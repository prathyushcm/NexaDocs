/**
 * Embedding provider contract for NexaDocs (Next.js + Vercel).
 *
 * Database compatibility invariants (existing live Supabase schema):
 * - Table: `public.document_embeddings`
 * - Column: `embedding extensions.vector(384) NOT NULL`
 * - Constraint: `CHECK (embedding_dim = 384)`
 * - Model: `all-MiniLM-L6-v2` (L2-normalized cosine similarity)
 * - RPC: `public.match_document_chunks(..., expected_model := 'all-MiniLM-L6-v2')`
 *
 * Architecture note:
 * - PyTorch + `sentence-transformers` exceeds Vercel serverless bundle limits (>2 GB).
 * - Hugging Face's Inference Providers router (`router.huggingface.co`) no longer
 *   provides monthly free credits for free accounts ($0.00 / HTTP 402 without credits).
 * - `RemoteFastApiEmbeddingProvider` (`service-client.ts`) targets the companion
 *   Python FastAPI microservice in `services/embedding_service/` (free-tier hosting
 *   is selected and deployed separately by the operator).
 */

export const REQUIRED_EMBEDDING_MODEL = "all-MiniLM-L6-v2" as const;
export const REQUIRED_EMBEDDING_DIMENSION = 384 as const;

export type EmbeddingProviderId =
  | "huggingface-router"
  | "python-fastapi-service"
  | "onnx-local";

export interface EmbeddingProviderMetadata {
  readonly id: EmbeddingProviderId;
  readonly modelName: typeof REQUIRED_EMBEDDING_MODEL;
  readonly dimension: typeof REQUIRED_EMBEDDING_DIMENSION;
}

export interface EmbeddingProvider {
  readonly metadata: EmbeddingProviderMetadata;
  /** Encode a batch of document chunks into L2-normalized 384-dim float vectors. */
  embedDocuments(texts: readonly string[]): Promise<number[][]>;
  /** Encode a single user query into an L2-normalized 384-dim float vector. */
  embedQuery(query: string): Promise<number[]>;
}

/**
 * Validate dimensionality and L2-normalize a vector so cosine similarity via
 * pgvector `<=>` matches existing `IndexFlatIP` / `all-MiniLM-L6-v2` semantics.
 */
export function normalizeEmbeddingVector(
  raw: readonly number[],
  expectedDimension: number = REQUIRED_EMBEDDING_DIMENSION,
): number[] {
  if (raw.length !== expectedDimension) {
    throw new Error(
      `Embedding dimension mismatch: expected ${expectedDimension}, received ${raw.length}.`,
    );
  }

  let sumSq = 0;
  for (let i = 0; i < raw.length; i++) {
    const value = raw[i];
    if (!Number.isFinite(value)) {
      throw new Error("Embedding vector contains non-finite values.");
    }
    sumSq += value * value;
  }

  const norm = Math.sqrt(sumSq);
  if (norm <= 0) {
    throw new Error("Embedding vector has zero norm and cannot be normalized.");
  }

  return raw.map((value) => value / norm);
}
