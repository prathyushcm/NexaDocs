"""Persistent local FAISS vector database for document chunk embeddings."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from config.settings import settings
from src.ingestion.text_splitter import DocumentChunk
from src.utils.logger import get_logger

logger = get_logger(__name__)

try:
    import faiss
except ImportError:  # pragma: no cover - surfaced clearly at runtime
    faiss = None  # type: ignore[assignment]


class VectorStoreError(Exception):
    """Raised when FAISS operations fail or index dependencies are missing."""


class FAISSVectorStore:
    """Manages a FAISS IndexFlatIP (cosine similarity) paired with JSON chunk metadata.

    Because embeddings are L2-normalized before insertion and search, inner product
    equals cosine similarity in [-1, 1] (higher is more relevant).
    """

    def __init__(
        self,
        index_path: Path = settings.faiss_index_file,
        chunks_path: Path = settings.chunks_store_file,
    ) -> None:
        if faiss is None:
            raise VectorStoreError(
                "faiss-cpu is not installed. Install it with: pip install faiss-cpu"
            )
        self.index_path = Path(index_path)
        self.chunks_path = Path(chunks_path)
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        self.chunks_path.parent.mkdir(parents=True, exist_ok=True)

        self.index: Any = None
        self.chunks: list[DocumentChunk] = []
        self.dimension: int | None = None
        self.load()

    @property
    def total_vectors(self) -> int:
        return int(self.index.ntotal) if self.index is not None else 0

    @property
    def is_ready(self) -> bool:
        return self.index is not None and self.total_vectors > 0 and len(self.chunks) > 0

    def get_status(self) -> dict[str, Any]:
        """Return a summary of the current vector store state."""
        doc_ids = {
            c.metadata.get("doc_id")
            for c in self.chunks
            if c.metadata.get("doc_id") is not None
        }
        return {
            "ready": self.is_ready,
            "total_vectors": self.total_vectors,
            "total_chunks": len(self.chunks),
            "unique_documents": len(doc_ids),
            "dimension": self.dimension,
            "index_exists": self.index_path.exists(),
            "index_path": str(self.index_path),
        }

    def load(self) -> bool:
        """Load FAISS index and chunk metadata from disk if present."""
        if not self.index_path.exists() or not self.chunks_path.exists():
            self.index = None
            self.chunks = []
            self.dimension = None
            return False

        try:
            loaded_index = faiss.read_index(str(self.index_path))
            with self.chunks_path.open("r", encoding="utf-8") as f:
                raw_chunks = json.load(f)
            loaded_chunks = [DocumentChunk.from_dict(item) for item in raw_chunks]

            if loaded_index.ntotal != len(loaded_chunks):
                logger.warning(
                    "FAISS index count (%d) does not match metadata count (%d). Resetting index.",
                    loaded_index.ntotal,
                    len(loaded_chunks),
                )
                self.index = None
                self.chunks = []
                self.dimension = None
                return False

            self.index = loaded_index
            self.chunks = loaded_chunks
            self.dimension = int(loaded_index.d)
            logger.info(
                "Loaded FAISS index with %d vectors (dim=%d).",
                self.total_vectors,
                self.dimension,
            )
            return True
        except Exception as exc:
            logger.warning("Could not load existing FAISS index: %s", exc)
            self.index = None
            self.chunks = []
            self.dimension = None
            return False

    def save(self) -> None:
        """Persist FAISS index and chunk metadata to disk."""
        if self.index is None or len(self.chunks) == 0:
            self._delete_files()
            return
        try:
            faiss.write_index(self.index, str(self.index_path))
            with self.chunks_path.open("w", encoding="utf-8") as f:
                json.dump(
                    [c.to_dict() for c in self.chunks],
                    f,
                    indent=2,
                    ensure_ascii=False,
                )
            logger.info("Saved FAISS index (%d vectors) to %s", self.total_vectors, self.index_path)
        except Exception as exc:
            raise VectorStoreError(f"Failed to save FAISS index: {exc}") from exc

    def _delete_files(self) -> None:
        if self.index_path.exists():
            self.index_path.unlink()
        if self.chunks_path.exists():
            self.chunks_path.unlink()

    def _ensure_index(self, dim: int) -> None:
        if self.index is None:
            self.index = faiss.IndexFlatIP(dim)
            self.dimension = dim
        elif self.dimension != dim:
            raise VectorStoreError(
                f"Embedding dimension mismatch: index expects {self.dimension}, got {dim}."
            )

    def add_chunks(self, chunks: list[DocumentChunk], embeddings: np.ndarray) -> int:
        """Add document chunks and their L2-normalized embeddings to the FAISS index."""
        if not chunks:
            return 0

        vectors = np.asarray(embeddings, dtype=np.float32)
        if vectors.ndim != 2 or vectors.shape[0] != len(chunks):
            raise VectorStoreError(
                f"Embeddings shape {vectors.shape} does not match {len(chunks)} chunks."
            )

        faiss.normalize_L2(vectors)
        self._ensure_index(vectors.shape[1])

        self.index.add(vectors)
        self.chunks.extend(chunks)
        self.save()
        return len(chunks)

    def search(
        self,
        query_embedding: np.ndarray,
        top_k: int = settings.top_k,
        min_score: float = settings.min_similarity_score,
    ) -> list[tuple[DocumentChunk, float]]:
        """Search the FAISS index and return (chunk, cosine_similarity) pairs."""
        if not self.is_ready or top_k <= 0:
            return []

        query_vec = np.asarray(query_embedding, dtype=np.float32)
        if query_vec.ndim == 1:
            query_vec = query_vec.reshape(1, -1)
        if query_vec.shape[1] != self.dimension:
            raise VectorStoreError(
                f"Query embedding dim ({query_vec.shape[1]}) != index dim ({self.dimension})."
            )

        faiss.normalize_L2(query_vec)
        k = min(top_k, self.total_vectors)
        scores, indices = self.index.search(query_vec, k)

        results: list[tuple[DocumentChunk, float]] = []
        for score, idx in zip(scores[0], indices[0]):
            if idx < 0 or idx >= len(self.chunks):
                continue
            sim_score = float(score)
            if sim_score >= min_score:
                results.append((self.chunks[int(idx)], sim_score))

        return results

    def get_chunks_by_doc_id(self, doc_id: str) -> list[DocumentChunk]:
        """Return all stored chunks belonging to a specific document ID."""
        return [c for c in self.chunks if c.metadata.get("doc_id") == doc_id]

    def remove_by_doc_id(self, doc_id: str) -> int:
        """Remove all chunks for a document and rebuild the FAISS index cleanly.

        Rebuilding guarantees deleted vectors cannot ever appear in search results.
        """
        if self.index is None or not self.chunks:
            return 0

        keep_indices = [
            i for i, chunk in enumerate(self.chunks) if chunk.metadata.get("doc_id") != doc_id
        ]
        removed_count = len(self.chunks) - len(keep_indices)
        if removed_count == 0:
            return 0

        if not keep_indices:
            self.clear()
            return removed_count

        # Reconstruct vectors directly from IndexFlatIP (no re-embedding needed)
        dim = self.dimension or int(self.index.d)
        kept_vectors = np.vstack(
            [self.index.reconstruct(int(idx)) for idx in keep_indices]
        ).astype(np.float32)

        new_index = faiss.IndexFlatIP(dim)
        new_index.add(kept_vectors)

        self.index = new_index
        self.chunks = [self.chunks[i] for i in keep_indices]
        self.dimension = dim
        self.save()
        logger.info("Removed %d chunk(s) for doc_id='%s' and rebuilt FAISS index.", removed_count, doc_id)
        return removed_count

    def clear(self) -> None:
        """Delete all indexed vectors and metadata from memory and disk."""
        self.index = None
        self.chunks = []
        self.dimension = None
        self._delete_files()
        logger.info("Cleared FAISS vector store.")
