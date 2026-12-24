"""Text cleaning and normalization utilities for extracted document text."""

from __future__ import annotations

import re
import unicodedata


_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff\u00ad]")
_HYPHEN_LINEBREAK_RE = re.compile(r"(\w)-\s*\n\s*(\w)")
_MULTI_SPACE_RE = re.compile(r"[ \t\f\v]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_TRAILING_SPACE_RE = re.compile(r"[ \t]+\n")
_LEADING_SPACE_RE = re.compile(r"\n[ \t]+")


def clean_text(text: str) -> str:
    """Clean extracted PDF/TXT text while keeping readable paragraph structure.

    Steps:
    1. Normalize Unicode compatibility characters (NFKC).
    2. Normalize line endings to '\\n'.
    3. Remove zero-width and soft-hyphen characters.
    4. Rejoin words broken across PDF line wraps (e.g., 're-\\ntrieval' -> 'retrieval').
    5. Collapse repeated spaces/tabs and excessive blank lines.
    """
    if not text:
        return ""

    # 1. Unicode normalization
    cleaned = unicodedata.normalize("NFKC", text)

    # 2. Standardize line endings
    cleaned = cleaned.replace("\r\n", "\n").replace("\r", "\n")

    # 3. Strip invisible control characters
    cleaned = _ZERO_WIDTH_RE.sub("", cleaned)

    # 4. Rejoin hyphenated line breaks typical in PDF layouts
    cleaned = _HYPHEN_LINEBREAK_RE.sub(r"\1\2", cleaned)

    # 5. Normalize horizontal and vertical whitespace
    cleaned = _MULTI_SPACE_RE.sub(" ", cleaned)
    cleaned = _TRAILING_SPACE_RE.sub("\n", cleaned)
    cleaned = _LEADING_SPACE_RE.sub("\n", cleaned)
    cleaned = _MULTI_NEWLINE_RE.sub("\n\n", cleaned)

    return cleaned.strip()
