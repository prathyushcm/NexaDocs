"""Unit tests for PDF and TXT document loading and error handling."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.ingestion.document_loader import DocumentLoadError, load_document, load_pdf, load_txt


def _write_minimal_pdf(path: Path, text: str) -> None:
    """Create a valid single-page PDF with Helvetica text without extra dependencies."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")

    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        (
            b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n"
        ),
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        (
            f"5 0 obj << /Length {len(stream)} >> stream\n".encode("ascii")
            + stream
            + b"\nendstream endobj\n"
        ),
    ]

    buffer = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objects:
        offsets.append(len(buffer))
        buffer.extend(obj)

    xref_pos = len(buffer)
    buffer.extend(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buffer.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        buffer.extend(f"{offset:010d} 00000 n \n".encode("ascii"))

    buffer.extend(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode(
            "ascii"
        )
    )
    path.write_bytes(bytes(buffer))


def test_load_txt_success(tmp_path: Path) -> None:
    txt_file = tmp_path / "sample.txt"
    txt_file.write_text("Hello RAG world.\nThis is a test.", encoding="utf-8")

    docs = load_txt(txt_file, doc_id="doc_1", display_name="sample.txt")
    assert len(docs) == 1
    assert "Hello RAG world." in docs[0].text
    assert docs[0].metadata["doc_id"] == "doc_1"
    assert docs[0].metadata["document_name"] == "sample.txt"
    assert docs[0].metadata["page_number"] == 1
    assert docs[0].metadata["file_type"] == "txt"


def test_load_txt_empty_raises(tmp_path: Path) -> None:
    empty_file = tmp_path / "empty.txt"
    empty_file.write_bytes(b"")
    with pytest.raises(DocumentLoadError, match="empty"):
        load_txt(empty_file)


def test_load_txt_whitespace_raises(tmp_path: Path) -> None:
    ws_file = tmp_path / "ws.txt"
    ws_file.write_text("   \n\t  \n", encoding="utf-8")
    with pytest.raises(DocumentLoadError, match="whitespace"):
        load_txt(ws_file)


def test_load_pdf_success(tmp_path: Path) -> None:
    pdf_file = tmp_path / "sample.pdf"
    _write_minimal_pdf(pdf_file, "Retrieval Augmented Generation works locally.")

    docs = load_pdf(pdf_file, doc_id="doc_pdf", display_name="sample.pdf")
    assert len(docs) == 1
    assert "Retrieval Augmented Generation" in docs[0].text
    assert docs[0].metadata["page_number"] == 1
    assert docs[0].metadata["file_type"] == "pdf"


def test_load_corrupted_pdf_raises(tmp_path: Path) -> None:
    bad_pdf = tmp_path / "corrupt.pdf"
    bad_pdf.write_bytes(b"not actually a pdf file")
    with pytest.raises(DocumentLoadError):
        load_pdf(bad_pdf)


def test_load_unsupported_extension_raises(tmp_path: Path) -> None:
    bad_ext = tmp_path / "notes.docx"
    bad_ext.write_text("hello", encoding="utf-8")
    with pytest.raises(DocumentLoadError, match="Unsupported file extension"):
        load_document(bad_ext)
