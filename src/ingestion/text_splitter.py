"""Split cleaned documents into overlapping chunks with full metadata preservation."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from config.settings import settings
from src.ingestion.document_loader import LoadedDocument
from src.ingestion.text_cleaner import clean_text
from src.utils.logger import get_logger

logger = get_logger(__name__)


@dataclass
class DocumentChunk:
    """A single chunk ready for embedding and vector indexing."""

    chunk_id: str
    text: str
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "text": self.text,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> DocumentChunk:
        return cls(
            chunk_id=data["chunk_id"],
            text=data["text"],
            metadata=dict(data.get("metadata", {})),
        )


def split_documents(
    documents: list[LoadedDocument],
    chunk_size: int = settings.chunk_size,
    chunk_overlap: int = settings.chunk_overlap,
) -> list[DocumentChunk]:
    """Clean and split loaded documents into overlapping text chunks.

    Raises:
        ValueError: If chunk_size or chunk_overlap settings are invalid.
    """
    if chunk_size <= 0:
        raise ValueError("chunk_size must be a positive integer.")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and strictly less than chunk_size.")

    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", "? ", "! ", "; ", ", ", " ", ""],
        length_function=len,
        is_separator_regex=False,
    )

    chunks: list[DocumentChunk] = []
    chunk_counter = 0

    for doc in documents:
        cleaned = clean_text(doc.text)
        if not cleaned:
            continue

        pieces = splitter.split_text(cleaned)
        doc_id = str(doc.metadata.get("doc_id", "doc"))
        doc_name = str(doc.metadata.get("document_name", "unknown"))
        page_number = doc.metadata.get("page_number")

        for piece_index, piece in enumerate(pieces, start=1):
            piece_text = piece.strip()
            if not piece_text:
                continue

            chunk_counter += 1
            chunk_id = f"{doc_id}_p{page_number or 0}_c{piece_index}"
            source_location = (
                f"{doc_name} | Page {page_number} | Chunk {chunk_counter}"
                if page_number is not None
                else f"{doc_name} | Chunk {chunk_counter}"
            )

            chunk_meta = dict(doc.metadata)
            chunk_meta.update(
                {
                    "chunk_id": chunk_id,
                    "chunk_index": chunk_counter,
                    "page_chunk_index": piece_index,
                    "char_count": len(piece_text),
                    "source_location": source_location,
                }
            )
            chunks.append(DocumentChunk(chunk_id=chunk_id, text=piece_text, metadata=chunk_meta))

    logger.info(
        "Split %d document segment(s) into %d chunk(s) (size=%d, overlap=%d)",
        len(documents),
        len(chunks),
        chunk_size,
        chunk_overlap,
    )
    return chunks
