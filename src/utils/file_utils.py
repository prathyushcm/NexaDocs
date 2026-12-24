"""File validation, hashing, size formatting, and document registry helpers."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config.settings import settings
from src.utils.logger import get_logger

logger = get_logger(__name__)


def sanitize_filename(filename: str) -> str:
    """Make a filename safe for local storage while keeping its extension."""
    name = Path(filename).name
    stem = Path(name).stem
    suffix = Path(name).suffix.lower()
    safe_stem = re.sub(r"[^a-zA-Z0-9._-]+", "_", stem).strip("._-") or "document"
    return f"{safe_stem}{suffix}"


def compute_sha256(data: bytes) -> str:
    """Compute SHA-256 hex digest for deduplication."""
    return hashlib.sha256(data).hexdigest()


def compute_file_sha256(path: Path) -> str:
    """Compute SHA-256 hex digest of a file on disk."""
    hasher = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            hasher.update(block)
    return hasher.hexdigest()


def format_file_size(num_bytes: int) -> str:
    """Format byte count into a human-readable string."""
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024**2:
        return f"{num_bytes / 1024:.1f} KB"
    if num_bytes < 1024**3:
        return f"{num_bytes / (1024**2):.2f} MB"
    return f"{num_bytes / (1024**3):.2f} GB"


def validate_uploaded_file(
    filename: str,
    file_bytes: bytes,
    allowed_extensions: tuple[str, ...] = settings.allowed_extensions,
    max_size_mb: int = settings.max_file_size_mb,
) -> tuple[bool, str]:
    """Validate file extension, non-emptiness, and maximum allowed size."""
    suffix = Path(filename).suffix.lower()
    if suffix not in allowed_extensions:
        allowed_str = ", ".join(allowed_extensions)
        return False, f"Unsupported file type '{suffix or 'unknown'}'. Allowed: {allowed_str}."

    if not file_bytes or len(file_bytes) == 0:
        return False, "The uploaded file is empty (0 bytes)."

    max_bytes = max_size_mb * 1024 * 1024
    if len(file_bytes) > max_bytes:
        return (
            False,
            f"File exceeds the maximum allowed size of {max_size_mb} MB "
            f"({format_file_size(len(file_bytes))}).",
        )

    # Lightweight content signature verification to block spoofed/binary payloads
    head = file_bytes[:1024]
    if suffix == ".pdf":
        if b"%PDF-" not in head:
            return False, "Invalid PDF file signature. Upload a valid PDF document."
    elif suffix == ".txt":
        if b"\x00" in head or head.startswith((b"MZ", b"\x7fELF", b"\xca\xfe\xba\xbe", b"PK\x03\x04")):
            return False, "Invalid TXT file content. Binary or executable files are not allowed."

    return True, "Valid file."


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


class DocumentRegistry:
    """Persistent JSON registry tracking uploaded documents and indexing status."""

    def __init__(self, registry_path: Path = settings.registry_file) -> None:
        self.registry_path = registry_path
        self.registry_path.parent.mkdir(parents=True, exist_ok=True)
        self._records: dict[str, dict[str, Any]] = self._load()

    def _load(self) -> dict[str, dict[str, Any]]:
        if not self.registry_path.exists():
            return {}
        try:
            with self.registry_path.open("r", encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, OSError) as exc:
            logger.warning("Failed to load document registry: %s. Starting fresh.", exc)
            return {}

    def _save(self) -> None:
        with self.registry_path.open("w", encoding="utf-8") as f:
            json.dump(self._records, f, indent=2, ensure_ascii=False)

    def upsert(self, doc_id: str, record: dict[str, Any]) -> None:
        """Insert or update a document metadata record."""
        self._records[doc_id] = record
        self._save()

    def get(self, doc_id: str) -> dict[str, Any] | None:
        return self._records.get(doc_id)

    def find_by_hash(self, file_hash: str) -> dict[str, Any] | None:
        """Return an existing indexed/processing record matching the file hash."""
        for record in self._records.values():
            if record.get("file_hash") == file_hash and record.get("status") != "Failed":
                return record
        return None

    def list_all(self) -> list[dict[str, Any]]:
        """Return all records sorted newest-first."""
        records = list(self._records.values())
        records.sort(key=lambda r: r.get("upload_date", ""), reverse=True)
        return records

    def remove(self, doc_id: str) -> dict[str, Any] | None:
        """Remove a document record by ID and persist."""
        removed = self._records.pop(doc_id, None)
        if removed is not None:
            self._save()
        return removed

    def clear(self) -> None:
        self._records = {}
        self._save()
