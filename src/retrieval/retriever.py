"""Semantic retriever connecting the embedding model and FAISS vector store."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from config.settings import settings
from src.embeddings.embedding_model import EmbeddingModel
from src.vectorstore.faiss_store import FAISSVectorStore


@dataclass
class RetrievedChunk:
    """A retrieved document chunk enriched with rank and similarity score."""

    rank: int
    chunk_id: str
    text: str
    score: float
    metadata: dict[str, Any]

    @property
    def document_name(self) -> str:
        return str(self.metadata.get("document_name", "Unknown document"))

    @property
    def page_number(self) -> int | None:
        val = self.metadata.get("page_number")
        return int(val) if val is not None else None

    @property
    def source_location(self) -> str:
        return str(
            self.metadata.get(
                "source_location",
                f"{self.document_name}"
                + (f" | Page {self.page_number}" if self.page_number is not None else ""),
            )
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "rank": self.rank,
            "chunk_id": self.chunk_id,
            "document_name": self.document_name,
            "page_number": self.page_number,
            "score": round(self.score, 4),
            "source_location": self.source_location,
            "text": self.text,
            "metadata": self.metadata,
        }


class SemanticRetriever:
    """Embeds a user query and retrieves the top-K most relevant chunks from a vector store."""

    def __init__(
        self,
        embedding_model: EmbeddingModel,
        vector_store: FAISSVectorStore | Any,
        top_k: int = settings.top_k,
        min_score: float = settings.min_similarity_score,
    ) -> None:
        self.embedding_model = embedding_model
        self.vector_store = vector_store
        self.top_k = top_k
        self.min_score = min_score

    def retrieve(
        self,
        query: str,
        top_k: int | None = None,
        min_score: float | None = None,
        filter_document_ids: Sequence[str] | None = None,
    ) -> list[RetrievedChunk]:
        """Return top-K relevant chunks ordered by descending cosine similarity."""
        if not query or not query.strip():
            return []

        is_pgvector = getattr(self.vector_store, "backend_name", "faiss") == "pgvector"
        if not is_pgvector and not self.vector_store.is_ready:
            return []

        k = top_k if top_k is not None else self.top_k
        threshold = min_score if min_score is not None else self.min_score

        query_vec = self.embedding_model.embed_query(query)
        if is_pgvector:
            raw_results = self.vector_store.search(
                query_vec,
                top_k=k,
                min_score=threshold,
                expected_model=self.embedding_model.model_name,
                filter_document_ids=filter_document_ids,
            )
        else:
            raw_results = self.vector_store.search(query_vec, top_k=k, min_score=threshold)
            if filter_document_ids is not None:
                allowed = {str(d) for d in filter_document_ids}
                raw_results = [
                    (chunk, score)
                    for chunk, score in raw_results
                    if str(chunk.metadata.get("doc_id") or "") in allowed
                ]

        retrieved: list[RetrievedChunk] = []
        for rank, (chunk, score) in enumerate(raw_results, start=1):
            retrieved.append(
                RetrievedChunk(
                    rank=rank,
                    chunk_id=chunk.chunk_id,
                    text=chunk.text,
                    score=score,
                    metadata=chunk.metadata,
                )
            )
        return retrieved
