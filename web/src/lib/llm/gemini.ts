/**
 * Server-only Google Gemini Free-Tier client via official `@google/genai` SDK.
 * Mirrors Python `src/llm/gemini_client.py` security & free-tier guarantees:
 * - Reads `GEMINI_API_KEY` server-side only (never NEXT_PUBLIC_, never logged).
 * - Explicitly sets `vertexai: false`.
 * - Enforces verified free-tier Flash allowlist; never silently switches to paid models.
 */

import { GoogleGenAI } from "@google/genai";
import { SYSTEM_PROMPT } from "./prompt-templates.ts";

export const DEFAULT_FREE_TIER_MODEL = "gemini-3.5-flash-lite";
export const FREE_TIER_FLASH_MODELS = new Set<string>([
  "gemini-3.5-flash-lite",
  "gemini-3.1-flash-lite",
  "gemini-3.6-flash",
  "gemini-3.8-flash",
]);

export class GeminiClientError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "GeminiClientError";
  }
}

function normalizeModelId(raw: string): string {
  const cleaned = (raw ?? "").trim();
  const stripped = cleaned.startsWith("models/") ? cleaned.slice("models/".length) : cleaned;
  return stripped.toLowerCase();
}

function redactSecret(text: string, secret: string): string {
  if (!secret || secret.length < 6) return text;
  return text.split(secret).join("[REDACTED]");
}

function isPlaceholderValue(val: string): boolean {
  const low = val.trim().toLowerCase();
  return !low || low.includes("your_") || low.includes("replace-with") || low.startsWith("[");
}

export function getGeminiConfig(): {
  apiKey: string;
  model: string;
  temperature: number;
  maxOutputTokens: number;
  timeoutMs: number;
} {
  const apiKey = (process.env.GEMINI_API_KEY ?? "").trim();
  if (!apiKey || isPlaceholderValue(apiKey)) {
    throw new GeminiClientError(
      "GEMINI_API_KEY is not configured on the server. Add a real Google AI Studio key in web/.env.local or Vercel.",
    );
  }
  const requested = normalizeModelId(
    process.env.GEMINI_MODEL ?? DEFAULT_FREE_TIER_MODEL,
  );
  if (!FREE_TIER_FLASH_MODELS.has(requested)) {
    const allowed = Array.from(FREE_TIER_FLASH_MODELS).sort().join(", ");
    throw new GeminiClientError(
      `Model '${requested}' is not permitted in free-tier-only mode. Allowed Flash models: ${allowed}.`,
    );
  }
  const temp = Number(process.env.LLM_TEMPERATURE ?? "0.1");
  const maxOut = Number.parseInt(process.env.GEMINI_MAX_OUTPUT_TOKENS ?? "1024", 10);
  const rawTimeoutSec = Number.parseInt(process.env.GEMINI_TIMEOUT_SECONDS ?? "60", 10);
  const timeoutSec =
    Number.isFinite(rawTimeoutSec) && rawTimeoutSec >= 5 && rawTimeoutSec <= 300
      ? rawTimeoutSec
      : 60;
  return {
    apiKey,
    model: requested,
    temperature: Number.isFinite(temp) ? temp : 0.1,
    maxOutputTokens: Number.isFinite(maxOut) && maxOut >= 64 ? maxOut : 1024,
    timeoutMs: timeoutSec * 1000,
  };
}

export function isGeminiConfigured(): boolean {
  const key = (process.env.GEMINI_API_KEY ?? "").trim();
  return Boolean(key) && !isPlaceholderValue(key);
}

export function classifyGeminiError(
  err: unknown,
  apiKey: string,
  modelName: string,
): string {
  const raw = redactSecret(
    err instanceof Error ? err.message : String(err ?? ""),
    apiKey,
  );
  const low = raw.toLowerCase();
  const status = (err as { status?: number; code?: number })?.status ?? (err as { code?: number })?.code;

  if (
    status === 429 ||
    low.includes("resource_exhausted") ||
    low.includes("rate limit") ||
    low.includes("quota") ||
    low.includes("429")
  ) {
    return "Google Gemini free-tier rate limit or quota has been reached. Please wait briefly and retry.";
  }
  if (
    status === 401 ||
    status === 403 ||
    low.includes("api_key_invalid") ||
    low.includes("invalid api key") ||
    low.includes("unauthorized")
  ) {
    return "GEMINI_API_KEY was rejected as invalid or unauthorized.";
  }
  if (status === 404 || low.includes("not_found") || low.includes("deprecated")) {
    const allowed = Array.from(FREE_TIER_FLASH_MODELS).sort().join(", ");
    return `Gemini model '${modelName}' is unavailable or retired. Set GEMINI_MODEL to one of: ${allowed}.`;
  }
  if (low.includes("timeout") || low.includes("deadline")) {
    return "Google Gemini request timed out. Please retry.";
  }
  return "Google Gemini request failed. Please try again later.";
}

function isTransientGeminiError(err: unknown): boolean {
  const status =
    (err as { status?: number; code?: number })?.status ??
    (err as { code?: number })?.code;
  if (status === 401 || status === 403 || status === 404 || status === 429) {
    return false;
  }
  if (status === 500 || status === 502 || status === 503 || status === 504) {
    return true;
  }
  const low = (err instanceof Error ? err.message : String(err ?? "")).toLowerCase();
  if (
    low.includes("resource_exhausted") ||
    low.includes("quota") ||
    low.includes("api_key_invalid") ||
    low.includes("invalid api key")
  ) {
    return false;
  }
  return (
    low.includes("unavailable") ||
    low.includes("deadline") ||
    low.includes("timeout") ||
    low.includes("fetch failed") ||
    low.includes("econnreset")
  );
}

async function withSingleTransientRetry<T>(fn: () => Promise<T>): Promise<T> {
  try {
    return await fn();
  } catch (err) {
    if (!isTransientGeminiError(err)) throw err;
    await new Promise((resolve) => setTimeout(resolve, 600 + Math.floor(Math.random() * 350)));
    return fn();
  }
}

export async function generateGeminiAnswer(
  prompt: string,
  systemPrompt: string = SYSTEM_PROMPT,
): Promise<{ text: string; model: string }> {
  const cfg = getGeminiConfig();
  const ai = new GoogleGenAI({
    apiKey: cfg.apiKey,
    vertexai: false,
    httpOptions: { timeout: cfg.timeoutMs },
  });
  try {
    const response = await withSingleTransientRetry(() =>
      ai.models.generateContent({
        model: cfg.model,
        contents: prompt,
        config: {
          systemInstruction: systemPrompt,
          temperature: cfg.temperature,
          maxOutputTokens: cfg.maxOutputTokens,
        },
      }),
    );
    const text = (response.text ?? "").trim();
    if (!text) {
      throw new GeminiClientError("Google Gemini returned an empty response.");
    }
    return { text, model: cfg.model };
  } catch (err) {
    if (err instanceof GeminiClientError) throw err;
    console.warn(`[nexadocs:gemini] generate failed: ${err instanceof Error ? err.name : "Error"}`);
    throw new GeminiClientError(classifyGeminiError(err, cfg.apiKey, cfg.model));
  }
}

export async function streamGeminiAnswer(
  prompt: string,
  systemPrompt: string = SYSTEM_PROMPT,
): Promise<{ stream: AsyncGenerator<string>; model: string }> {
  const cfg = getGeminiConfig();
  const ai = new GoogleGenAI({
    apiKey: cfg.apiKey,
    vertexai: false,
    httpOptions: { timeout: cfg.timeoutMs },
  });
  try {
    const responseStream = await withSingleTransientRetry(() =>
      ai.models.generateContentStream({
        model: cfg.model,
        contents: prompt,
        config: {
          systemInstruction: systemPrompt,
          temperature: cfg.temperature,
          maxOutputTokens: cfg.maxOutputTokens,
        },
      }),
    );

    async function* iterator(): AsyncGenerator<string> {
      for await (const chunk of responseStream) {
        const piece = chunk.text;
        if (piece) yield piece;
      }
    }

    return { stream: iterator(), model: cfg.model };
  } catch (err) {
    console.warn(`[nexadocs:gemini] stream init failed: ${err instanceof Error ? err.name : "Error"}`);
    throw new GeminiClientError(classifyGeminiError(err, cfg.apiKey, cfg.model));
  }
}
