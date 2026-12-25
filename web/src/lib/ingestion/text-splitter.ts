/**
 * Exact TypeScript mirror of Python `src/ingestion/text_splitter.py`
 * preserving NexaDocs defaults: chunkSize = 650, chunkOverlap = 120,
 * recursive separators, chunk codes, source_location, and token estimate.
 */

import { cleanText } from "./text-cleaner.ts";

export const DEFAULT_CHUNK_SIZE = 650;
export const DEFAULT_CHUNK_OVERLAP = 120;

const SEPARATORS = ["\n\n", "\n", ". ", "? ", "! ", "; ", ", ", " ", ""] as const;

export interface LoadedDocumentSegment {
  text: string;
  docId: string;
  documentName: string;
  pageNumber: number | null;
  totalPages: number;
  fileType: "pdf" | "txt";
}

export interface DocumentChunkRecord {
  chunkCode: string;
  chunkIndex: number;
  pageNumber: number | null;
  sourceLocation: string;
  content: string;
  tokenEstimate: number;
}

export function estimateTokens(text: string): number {
  if (!text.trim()) return 0;
  return Math.max(1, Math.floor(text.trim().split(/\s+/).length * 1.3));
}

function mergeSplits(
  splits: string[],
  separator: string,
  chunkSize: number,
  chunkOverlap: number,
): string[] {
  const docs: string[] = [];
  const current: string[] = [];
  let total = 0;
  const sepLen = separator.length;

  for (const piece of splits) {
    const pieceLen = piece.length;
    const projected = total + pieceLen + (current.length > 0 ? sepLen : 0);

    if (projected > chunkSize && current.length > 0) {
      const joined = current.join(separator).trim();
      if (joined) docs.push(joined);

      while (
        total > chunkOverlap ||
        (total + pieceLen + (current.length > 0 ? sepLen : 0) > chunkSize && total > 0)
      ) {
        const removed = current.shift();
        if (removed === undefined) break;
        total -= removed.length + (current.length > 0 ? sepLen : 0);
        if (total < 0) total = 0;
      }
    }

    current.push(piece);
    total += pieceLen + (current.length > 1 ? sepLen : 0);
  }

  if (current.length > 0) {
    const joined = current.join(separator).trim();
    if (joined) docs.push(joined);
  }

  return docs;
}

function recursiveSplit(
  text: string,
  separators: readonly string[],
  chunkSize: number,
  chunkOverlap: number,
): string[] {
  const finalChunks: string[] = [];
  let sep = separators[separators.length - 1];
  let remainingSeps: readonly string[] = [];

  for (let i = 0; i < separators.length; i++) {
    const candidate = separators[i];
    if (candidate === "" || text.includes(candidate)) {
      sep = candidate;
      remainingSeps = separators.slice(i + 1);
      break;
    }
  }

  const rawSplits = sep === "" ? Array.from(text) : text.split(sep);
  const goodSplits: string[] = [];

  for (const part of rawSplits) {
    if (part.length <= chunkSize) {
      if (part.length > 0) goodSplits.push(part);
    } else {
      if (goodSplits.length > 0) {
        finalChunks.push(...mergeSplits(goodSplits, sep, chunkSize, chunkOverlap));
        goodSplits.length = 0;
      }
      if (remainingSeps.length === 0) {
        for (let start = 0; start < part.length; start += Math.max(1, chunkSize - chunkOverlap)) {
          finalChunks.push(part.slice(start, start + chunkSize));
        }
      } else {
        finalChunks.push(...recursiveSplit(part, remainingSeps, chunkSize, chunkOverlap));
      }
    }
  }

  if (goodSplits.length > 0) {
    finalChunks.push(...mergeSplits(goodSplits, sep, chunkSize, chunkOverlap));
  }

  return finalChunks;
}

export function splitDocuments(
  segments: LoadedDocumentSegment[],
  chunkSize: number = DEFAULT_CHUNK_SIZE,
  chunkOverlap: number = DEFAULT_CHUNK_OVERLAP,
): DocumentChunkRecord[] {
  if (!Number.isInteger(chunkSize) || chunkSize <= 0) {
    throw new Error("chunkSize must be a positive integer.");
  }
  if (!Number.isInteger(chunkOverlap) || chunkOverlap < 0 || chunkOverlap >= chunkSize) {
    throw new Error("chunkOverlap must be >= 0 and strictly less than chunkSize.");
  }

  const chunks: DocumentChunkRecord[] = [];
  let counter = 0;

  for (const seg of segments) {
    const cleaned = cleanText(seg.text);
    if (!cleaned) continue;

    const pieces = recursiveSplit(cleaned, SEPARATORS, chunkSize, chunkOverlap);
    for (let i = 0; i < pieces.length; i++) {
      const pieceText = pieces[i].trim();
      if (!pieceText) continue;

      const chunkIndex = counter;
      counter += 1;
      const pageNum = seg.pageNumber;
      const chunkCode = `${seg.docId}_p${pageNum ?? 0}_c${i + 1}`;
      const sourceLocation =
        pageNum !== null
          ? `${seg.documentName} | Page ${pageNum} | Chunk ${counter}`
          : `${seg.documentName} | Chunk ${counter}`;

      chunks.push({
        chunkCode,
        chunkIndex,
        pageNumber: pageNum,
        sourceLocation,
        content: pieceText,
        tokenEstimate: estimateTokens(pieceText),
      });
    }
  }

  return chunks;
}
