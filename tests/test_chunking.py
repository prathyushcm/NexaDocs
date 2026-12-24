"""Unit tests for text cleaning, chunking, and metadata preservation."""

from __future__ import annotations

import pytest

from src.ingestion.document_loader import LoadedDocument
from src.ingestion.text_cleaner import clean_text
from src.ingestion.text_splitter import split_documents


def test_clean_text_normalizes_whitespace_and_hyphens() -> None:
    raw = "Re-\ntrieval\u200b   Augmented   Generation\r\n\r\n\r\n\r\nis   useful.  "
    cleaned = clean_text(raw)
    assert cleaned == "Retrieval Augmented Generation\n\nis useful."


def test_split_documents_preserves_metadata_and_overlap() -> None:
    long_text = " ".join(
        [f"Sentence number {i} explains a core concept of RAG systems." for i in range(1, 35)]
    )
    docs = [
        LoadedDocument(
            text=long_text,
            metadata={
                "doc_id": "doc_test",
                "document_name": "rag_notes.pdf",
                "page_number": 3,
                "source": "rag_notes.pdf",
                "file_type": "pdf",
            },
        )
    ]

    chunks = split_documents(docs, chunk_size=300, chunk_overlap=60)
    assert len(chunks) > 2
    for chunk in chunks:
        assert chunk.metadata["doc_id"] == "doc_test"
        assert chunk.metadata["document_name"] == "rag_notes.pdf"
        assert chunk.metadata["page_number"] == 3
        assert chunk.metadata["chunk_id"].startswith("doc_test_p3_c")
        assert "Page 3" in chunk.metadata["source_location"]
        assert len(chunk.text) <= 300


def test_split_documents_invalid_config_raises() -> None:
    doc = [LoadedDocument(text="Some sample text.", metadata={"doc_id": "d1"})]
    with pytest.raises(ValueError):
        split_documents(doc, chunk_size=0, chunk_overlap=0)
    with pytest.raises(ValueError):
        split_documents(doc, chunk_size=200, chunk_overlap=200)
