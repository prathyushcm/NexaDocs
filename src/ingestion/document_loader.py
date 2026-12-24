"""Load PDF and TXT documents while preserving page-level metadata."""

from __future__ import annotations

import io
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from src.utils.logger import get_logger

logger = get_logger(__name__)


def _import_pdf_reader():
    """Import PdfReader from pypdf (preferred) or PyPDF2 (fallback)."""
    try:
        from pypdf import PdfReader
        from pypdf.errors import PdfReadError

        return PdfReader, PdfReadError
    except ImportError:
        try:
            from PyPDF2 import PdfReader  # type: ignore[no-redef]
            from PyPDF2.errors import PdfReadError  # type: ignore[no-redef]

            return PdfReader, PdfReadError
        except ImportError as exc:
            raise DocumentLoadError(
                "Neither 'pypdf' nor 'PyPDF2' is installed. Install it with: pip install pypdf"
            ) from exc


class DocumentLoadError(Exception):
    """Raised when a document cannot be read, parsed, or contains no text."""


@dataclass
class LoadedDocument:
    """Represents extracted text from a single page (PDF) or file (TXT)."""

    text: str
    metadata: dict[str, Any] = field(default_factory=dict)


def load_pdf(file_path: Path, doc_id: str | None = None, display_name: str | None = None) -> list[LoadedDocument]:
    """Extract text page by page from a PDF file.

    Raises:
        DocumentLoadError: If the file is missing, empty, corrupted, encrypted, or has no text.
    """
    if not file_path.exists():
        raise DocumentLoadError(f"PDF file not found: {file_path}")
    if file_path.stat().st_size == 0:
        raise DocumentLoadError(f"PDF file is empty: {file_path.name}")

    doc_name = display_name or file_path.name
    PdfReader, PdfReadError = _import_pdf_reader()
    try:
        reader = PdfReader(str(file_path))
        if reader.is_encrypted:
            try:
                decrypted = reader.decrypt("")
                if decrypted == 0:
                    raise DocumentLoadError(f"PDF file is password-protected: {doc_name}")
            except Exception as exc:
                raise DocumentLoadError(f"PDF file is encrypted and cannot be read: {doc_name}") from exc

        if len(reader.pages) == 0:
            raise DocumentLoadError(f"PDF file has no pages: {doc_name}")

        documents: list[LoadedDocument] = []
        for page_index, page in enumerate(reader.pages, start=1):
            raw_text = page.extract_text() or ""
            if raw_text.strip():
                documents.append(
                    LoadedDocument(
                        text=raw_text,
                        metadata={
                            "doc_id": doc_id or file_path.stem,
                            "document_name": doc_name,
                            "page_number": page_index,
                            "total_pages": len(reader.pages),
                            "source": str(file_path),
                            "file_type": "pdf",
                        },
                    )
                )

        if not documents:
            raise DocumentLoadError(
                f"No extractable text found in PDF '{doc_name}'. "
                "It may be a scanned/image-only PDF."
            )

        logger.info("Loaded %d text page(s) from PDF '%s'", len(documents), doc_name)
        return documents

    except DocumentLoadError:
        raise
    except PdfReadError as exc:
        raise DocumentLoadError(f"Corrupted or invalid PDF file '{doc_name}': {exc}") from exc
    except Exception as exc:
        raise DocumentLoadError(f"Failed to read PDF '{doc_name}': {exc}") from exc


def load_txt(file_path: Path, doc_id: str | None = None, display_name: str | None = None) -> list[LoadedDocument]:
    """Load a plain text file with UTF-8/latin-1 fallback decoding."""
    if not file_path.exists():
        raise DocumentLoadError(f"Text file not found: {file_path}")
    if file_path.stat().st_size == 0:
        raise DocumentLoadError(f"Text file is empty: {file_path.name}")

    doc_name = display_name or file_path.name
    text = ""
    last_error: Exception | None = None

    for encoding in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
        try:
            text = file_path.read_text(encoding=encoding)
            break
        except UnicodeDecodeError as exc:
            last_error = exc
        except OSError as exc:
            raise DocumentLoadError(f"Failed to read text file '{doc_name}': {exc}") from exc
    else:
        raise DocumentLoadError(f"Unable to decode text file '{doc_name}': {last_error}")

    if not text.strip():
        raise DocumentLoadError(f"Text file '{doc_name}' contains only whitespace.")

    logger.info("Loaded text file '%s' (%d chars)", doc_name, len(text))
    return [
        LoadedDocument(
            text=text,
            metadata={
                "doc_id": doc_id or file_path.stem,
                "document_name": doc_name,
                "page_number": 1,
                "total_pages": 1,
                "source": str(file_path),
                "file_type": "txt",
            },
        )
    ]


def load_document(
    file_path: str | Path,
    doc_id: str | None = None,
    display_name: str | None = None,
) -> list[LoadedDocument]:
    """Dispatch document loading based on file extension (.pdf or .txt)."""
    path = Path(file_path)
    suffix = path.suffix.lower()

    if suffix == ".pdf":
        return load_pdf(path, doc_id=doc_id, display_name=display_name)
    if suffix == ".txt":
        return load_txt(path, doc_id=doc_id, display_name=display_name)

    raise DocumentLoadError(
        f"Unsupported file extension '{suffix or 'none'}' for '{path.name}'. "
        "Supported formats: .pdf, .txt."
    )


def load_pdf_bytes(
    file_bytes: bytes,
    filename: str,
    doc_id: str | None = None,
) -> list[LoadedDocument]:
    """Extract text page-by-page from raw PDF bytes without writing to local disk."""
    if not file_bytes:
        raise DocumentLoadError(f"PDF file is empty: {filename}")

    PdfReader, PdfReadError = _import_pdf_reader()
    try:
        reader = PdfReader(io.BytesIO(file_bytes))
        if reader.is_encrypted:
            try:
                decrypted = reader.decrypt("")
                if decrypted == 0:
                    raise DocumentLoadError(f"PDF file is password-protected: {filename}")
            except DocumentLoadError:
                raise
            except Exception as exc:
                raise DocumentLoadError(f"PDF file is encrypted and cannot be read: {filename}") from exc

        if len(reader.pages) == 0:
            raise DocumentLoadError(f"PDF file has no pages: {filename}")

        documents: list[LoadedDocument] = []
        for page_index, page in enumerate(reader.pages, start=1):
            raw_text = page.extract_text() or ""
            if raw_text.strip():
                documents.append(
                    LoadedDocument(
                        text=raw_text,
                        metadata={
                            "doc_id": doc_id or Path(filename).stem,
                            "document_name": filename,
                            "page_number": page_index,
                            "total_pages": len(reader.pages),
                            "source": filename,
                            "file_type": "pdf",
                        },
                    )
                )

        if not documents:
            raise DocumentLoadError(
                f"No extractable text found in PDF '{filename}'. "
                "It may be a scanned/image-only PDF."
            )

        logger.info("Loaded %d text page(s) from PDF bytes '%s'", len(documents), filename)
        return documents
    except DocumentLoadError:
        raise
    except PdfReadError as exc:
        raise DocumentLoadError(f"Corrupted or invalid PDF file '{filename}': {exc}") from exc
    except Exception as exc:
        raise DocumentLoadError(f"Failed to read PDF '{filename}': {exc}") from exc


def load_txt_bytes(
    file_bytes: bytes,
    filename: str,
    doc_id: str | None = None,
) -> list[LoadedDocument]:
    """Decode raw TXT bytes using UTF-8/cp1252/latin-1 fallback without disk I/O."""
    if not file_bytes:
        raise DocumentLoadError(f"Text file is empty: {filename}")

    text = ""
    last_error: Exception | None = None
    for encoding in ("utf-8", "utf-8-sig", "cp1252", "latin-1"):
        try:
            text = file_bytes.decode(encoding)
            break
        except UnicodeDecodeError as exc:
            last_error = exc
    else:
        raise DocumentLoadError(f"Unable to decode text file '{filename}': {last_error}")

    if not text.strip():
        raise DocumentLoadError(f"Text file '{filename}' contains only whitespace.")

    logger.info("Loaded text bytes '%s' (%d chars)", filename, len(text))
    return [
        LoadedDocument(
            text=text,
            metadata={
                "doc_id": doc_id or Path(filename).stem,
                "document_name": filename,
                "page_number": 1,
                "total_pages": 1,
                "source": filename,
                "file_type": "txt",
            },
        )
    ]


def load_document_bytes(
    filename: str,
    file_bytes: bytes,
    doc_id: str | None = None,
) -> list[LoadedDocument]:
    """Dispatch in-memory document loading based on filename extension (.pdf or .txt)."""
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        return load_pdf_bytes(file_bytes, filename=filename, doc_id=doc_id)
    if suffix == ".txt":
        return load_txt_bytes(file_bytes, filename=filename, doc_id=doc_id)

    raise DocumentLoadError(
        f"Unsupported file extension '{suffix or 'none'}' for '{filename}'. "
        "Supported formats: .pdf, .txt."
    )
