import {
  normalizeEmbeddingVector,
  REQUIRED_EMBEDDING_DIMENSION,
  REQUIRED_EMBEDDING_MODEL,
  type EmbeddingProvider,
} from "./provider.ts";

export class EmbeddingServiceError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "EmbeddingServiceError";
  }
}

function isPlaceholderValue(val: string): boolean {
  const low = val.trim().toLowerCase();
  return !low || low.includes("your_") || low.includes("replace-with") || low.startsWith("[");
}

export function getEmbeddingServiceConfig(): {
  url: string;
  secret: string;
} | null {
  const url = (process.env.EMBEDDING_SERVICE_URL ?? "").trim().replace(/\/+$/, "");
  const secret = (process.env.EMBEDDING_SERVICE_SECRET ?? "").trim();
  if (!url || !secret || isPlaceholderValue(url) || isPlaceholderValue(secret)) return null;
  if (!url.startsWith("https://") && !url.startsWith("http://")) return null;
  return { url, secret };
}

export function isEmbeddingServiceConfigured(): boolean {
  return getEmbeddingServiceConfig() !== null;
}

/**
 * Server-only HTTP client calling the configurable NexaDocs FastAPI embedding
 * service (`all-MiniLM-L6-v2`, 384-dim, L2-normalized).
 *
 * Never falls back silently to another model or dimensionality.
 */
export class RemoteFastApiEmbeddingProvider implements EmbeddingProvider {
  readonly metadata = {
    id: "python-fastapi-service" as const,
    modelName: REQUIRED_EMBEDDING_MODEL,
    dimension: REQUIRED_EMBEDDING_DIMENSION,
  };

  private readonly timeoutMs: number;
  private readonly maxBatchSize: number;

  constructor(options?: { timeoutMs?: number; maxBatchSize?: number }) {
    this.timeoutMs = options?.timeoutMs ?? 60_000;
    this.maxBatchSize = Math.max(1, Math.min(options?.maxBatchSize ?? 32, 64));
  }

  private async callEmbed(
    inputs: readonly string[],
    inputType: "document" | "query",
  ): Promise<number[][]> {
    const cfg = getEmbeddingServiceConfig();
    if (!cfg) {
      throw new EmbeddingServiceError(
        "Embedding service is not configured. Set EMBEDDING_SERVICE_URL and EMBEDDING_SERVICE_SECRET on the server to generate 384-dim all-MiniLM-L6-v2 vectors.",
      );
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);

    try {
      const resp = await fetch(`${cfg.url}/embed`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${cfg.secret}`,
        },
        body: JSON.stringify({ inputs: [...inputs], input_type: inputType }),
        signal: controller.signal,
        cache: "no-store",
      });

      if (resp.status === 401 || resp.status === 403) {
        throw new EmbeddingServiceError(
          "Embedding service rejected server authentication credentials.",
        );
      }
      if (resp.status === 429) {
        throw new EmbeddingServiceError(
          "Embedding service rate limit reached. Please retry shortly.",
        );
      }
      if (!resp.ok) {
        throw new EmbeddingServiceError(
          `Embedding service returned HTTP ${resp.status}. Please retry later.`,
        );
      }

      const data = (await resp.json()) as {
        model?: string;
        dimension?: number;
        embeddings?: unknown;
      };

      if (data.dimension !== REQUIRED_EMBEDDING_DIMENSION) {
        throw new EmbeddingServiceError(
          `Embedding service returned dimension ${String(data.dimension)}; expected ${REQUIRED_EMBEDDING_DIMENSION}.`,
        );
      }
      if (!Array.isArray(data.embeddings) || data.embeddings.length !== inputs.length) {
        throw new EmbeddingServiceError(
          "Embedding service returned an unexpected number of vectors.",
        );
      }

      return data.embeddings.map((row) => {
        if (!Array.isArray(row)) {
          throw new EmbeddingServiceError("Invalid embedding vector payload.");
        }
        return normalizeEmbeddingVector(
          row.map((v) => Number(v)),
          REQUIRED_EMBEDDING_DIMENSION,
        );
      });
    } catch (err) {
      if (err instanceof EmbeddingServiceError) throw err;
      if (err instanceof Error && err.name === "AbortError") {
        throw new EmbeddingServiceError(
          "Embedding service timed out (it may be waking from sleep). Please retry.",
        );
      }
      throw new EmbeddingServiceError(
        "Could not reach the configured embedding service. Verify EMBEDDING_SERVICE_URL and service health.",
      );
    } finally {
      clearTimeout(timer);
    }
  }

  async embedDocuments(texts: readonly string[]): Promise<number[][]> {
    if (texts.length === 0) return [];
    const output: number[][] = [];
    for (let i = 0; i < texts.length; i += this.maxBatchSize) {
      const batch = texts.slice(i, i + this.maxBatchSize);
      const vectors = await this.callEmbed(batch, "document");
      output.push(...vectors);
    }
    return output;
  }

  async embedQuery(query: string): Promise<number[]> {
    const trimmed = query.trim();
    if (!trimmed) {
      throw new EmbeddingServiceError("Query text cannot be empty.");
    }
    const [vec] = await this.callEmbed([trimmed], "query");
    return vec;
  }
}

export function formatPgVectorLiteral(vec: readonly number[]): string {
  const normalized = normalizeEmbeddingVector(vec, REQUIRED_EMBEDDING_DIMENSION);
  return `[${normalized.map((v) => v.toFixed(7)).join(",")}]`;
}
