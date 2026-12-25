import path from "node:path";
import type { LoadedDocumentSegment } from "./text-splitter.ts";

export class DocumentLoadError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "DocumentLoadError";
  }
}

export async function loadPdfBytes(
  bytes: Uint8Array,
  filename: string,
  docId: string,
): Promise<LoadedDocumentSegment[]> {
  if (!bytes || bytes.byteLength === 0) {
    throw new DocumentLoadError(`PDF file is empty: ${filename}`);
  }

  try {
    const { extractText, getDocumentProxy } = await import("unpdf");
    const pdf = await getDocumentProxy(new Uint8Array(bytes));
    const totalPages = pdf.numPages;

    if (totalPages <= 0) {
      throw new DocumentLoadError(`PDF file has no pages: ${filename}`);
    }

    const { text: pagesText } = await extractText(pdf, { mergePages: false });
    const segments: LoadedDocumentSegment[] = [];

    const pageArray = Array.isArray(pagesText) ? pagesText : [String(pagesText ?? "")];
    for (let i = 0; i < pageArray.length; i++) {
      const raw = String(pageArray[i] ?? "");
      if (raw.trim()) {
        segments.push({
          text: raw,
          docId,
          documentName: filename,
          pageNumber: i + 1,
          totalPages,
          fileType: "pdf",
        });
      }
    }

    if (segments.length === 0) {
      throw new DocumentLoadError(
        `No extractable text found in PDF '${filename}'. It may be a scanned/image-only PDF.`,
      );
    }

    return segments;
  } catch (err) {
    if (err instanceof DocumentLoadError) throw err;
    const low = err instanceof Error ? err.message.toLowerCase() : "";
    if (low.includes("password") || low.includes("encrypted")) {
      throw new DocumentLoadError(`PDF file is password-protected: ${filename}`);
    }
    throw new DocumentLoadError(`Corrupted or unreadable PDF file '${filename}'.`);
  }
}

export function loadTxtBytes(
  bytes: Uint8Array,
  filename: string,
  docId: string,
): LoadedDocumentSegment[] {
  if (!bytes || bytes.byteLength === 0) {
    throw new DocumentLoadError(`Text file is empty: ${filename}`);
  }

  let decoded = "";
  try {
    decoded = new TextDecoder("utf-8", { fatal: true }).decode(bytes);
  } catch {
    decoded = new TextDecoder("latin1").decode(bytes);
  }

  if (decoded.charCodeAt(0) === 0xfeff) {
    decoded = decoded.slice(1);
  }

  if (!decoded.trim()) {
    throw new DocumentLoadError(`Text file '${filename}' contains only whitespace.`);
  }

  return [
    {
      text: decoded,
      docId,
      documentName: filename,
      pageNumber: 1,
      totalPages: 1,
      fileType: "txt",
    },
  ];
}

export async function loadDocumentBytes(
  bytes: Uint8Array,
  filename: string,
  docId: string,
): Promise<LoadedDocumentSegment[]> {
  const ext = path.posix.extname(filename.replace(/\\/g, "/")).toLowerCase();
  if (ext === ".pdf") {
    return loadPdfBytes(bytes, filename, docId);
  }
  if (ext === ".txt") {
    return loadTxtBytes(bytes, filename, docId);
  }
  throw new DocumentLoadError(
    `Unsupported file extension '${ext || "none"}' for '${filename}'. Allowed: .pdf, .txt.`,
  );
}
