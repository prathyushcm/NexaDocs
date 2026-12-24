"""Local embedding model wrapper powered by sentence-transformers (all-MiniLM-L6-v2)."""

from __future__ import annotations

from typing import Sequence

import numpy as np

from config.settings import settings
from src.utils.logger import get_logger

logger = get_logger(__name__)


class EmbeddingModelError(Exception):
    """Raised when the local embedding model fails to load or encode."""


class EmbeddingModel:
    """Lazy-loading wrapper around SentenceTransformer producing L2-normalized vectors.

    Using L2-normalized float32 embeddings allows FAISS IndexFlatIP (inner product)
    to compute exact cosine similarity scores directly.
    """

    def __init__(self, model_name: str = settings.embedding_model_name) -> None:
        self.model_name = model_name
        self._model = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    def load(self) -> None:
        """Load the sentence-transformers model into memory if not already loaded."""
        if self._model is not None:
            return
        try:
            from sentence_transformers import SentenceTransformer

            logger.info("Loading local embedding model '%s'...", self.model_name)
            self._model = SentenceTransformer(self.model_name)
            logger.info("Embedding model '%s' loaded successfully.", self.model_name)
        except ImportError as exc:
            raise EmbeddingModelError(
                "sentence-transformers is not installed. "
                "Install it with: pip install sentence-transformers"
            ) from exc
        except Exception as exc:
            raise EmbeddingModelError(
                f"Failed to load embedding model '{self.model_name}': {exc}"
            ) from exc

    @property
    def dimension(self) -> int:
        """Return embedding vector dimensionality."""
        self.load()
        return int(self._model.get_sentence_embedding_dimension())

    def embed_texts(self, texts: Sequence[str], batch_size: int = 32) -> np.ndarray:
        """Encode a list of texts into L2-normalized float32 vectors of shape (N, D)."""
        if not texts:
            return np.empty((0, 0), dtype=np.float32)

        self.load()
        try:
            vectors = self._model.encode(
                list(texts),
                batch_size=batch_size,
                show_progress_bar=False,
                convert_to_numpy=True,
                normalize_embeddings=True,
            )
            return np.asarray(vectors, dtype=np.float32)
        except Exception as exc:
            raise EmbeddingModelError(f"Failed to generate embeddings: {exc}") from exc

    def embed_query(self, query: str) -> np.ndarray:
        """Encode a single user question into a normalized 2D float32 vector (1, D)."""
        if not query or not query.strip():
            raise ValueError("Query text cannot be empty.")
        return self.embed_texts([query.strip()])
