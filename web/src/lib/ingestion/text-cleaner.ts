/**
 * Exact TypeScript mirror of Python `src/ingestion/text_cleaner.py`.
 * Preserves Unicode NFKC normalization, zero-width stripping, hyphenated-word
 * reconstruction, and whitespace normalization.
 */

const ZERO_WIDTH_RE = /[\u200b\u200c\u200d\ufeff\u00ad]/g;
const HYPHEN_LINEBREAK_RE = /(\w)-\s*\n\s*(\w)/g;
const MULTI_SPACE_RE = /[ \t\f\v]+/g;
const TRAILING_SPACE_RE = /[ \t]+\n/g;
const LEADING_SPACE_RE = /\n[ \t]+/g;
const MULTI_NEWLINE_RE = /\n{3,}/g;

export function cleanText(text: string): string {
  if (!text) return "";

  return text
    .normalize("NFKC")
    .replace(/\r\n/g, "\n")
    .replace(/\r/g, "\n")
    .replace(ZERO_WIDTH_RE, "")
    .replace(HYPHEN_LINEBREAK_RE, "$1$2")
    .replace(MULTI_SPACE_RE, " ")
    .replace(TRAILING_SPACE_RE, "\n")
    .replace(LEADING_SPACE_RE, "\n")
    .replace(MULTI_NEWLINE_RE, "\n\n")
    .trim();
}
