"""Tests for FAISS vector storage, similarity search, persistence, and deletion."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from src.ingestion.text_splitter import DocumentChunk
from src.retrieval.retriever import SemanticRetriever
from src.vectorstore.faiss_store import FAISSVectorStore


class _KeywordEmbeddingModel:
    """Deterministic 3D embedding stub encoding topic axes [ml, nlp, rag]."""

    def _encode_one(self, text: str) -> np.ndarray:
        t = text.lower()
        vec = np.array(
            [
                1.0 + t.count("machine learning") + t.count("supervised"),
                1.0 + t.count("tokenization") + t.count("nlp"),
                1.0 + t.count("rag") + t.count("faiss"),
            ],
            dtype=np.float32,
        )
        return vec / np.linalg.norm(vec)

    def embed_texts(self, texts, batch_size=32) -> np.ndarray:
        return np.vstack([self._encode_one(t) for t in texts]).astype(np.float32)

    def embed_query(self, query: str) -> np.ndarray:
        return self._encode_one(query).reshape(1, -1)


def test_faiss_store_add_search_persist_and_remove(tmp_path: Path) -> None:
    index_path = tmp_path / "index.faiss"
    chunks_path = tmp_path / "chunks.json"

    embedder = _KeywordEmbeddingModel()
    store = FAISSVectorStore(index_path=index_path, chunks_path=chunks_path)

    chunks = [
        DocumentChunk(
            chunk_id="doc1_p1_c1",
            text="Supervised machine learning trains on labeled datasets.",
            metadata={"doc_id": "doc1", "document_name": "ml.txt", "page_number": 1},
        ),
        DocumentChunk(
            chunk_id="doc2_p1_c1",
            text="Tokenization splits text into words in NLP.",
            metadata={"doc_id": "doc2", "document_name": "nlp.txt", "page_number": 1},
        ),
        DocumentChunk(
            chunk_id="doc3_p2_c1",
            text="RAG retrieves chunks from FAISS for grounded answers.",
            metadata={"doc_id": "doc3", "document_name": "rag.txt", "page_number": 2},
        ),
    ]
    embeddings = embedder.embed_texts([c.text for c in chunks])
    assert store.add_chunks(chunks, embeddings) == 3
    assert store.total_vectors == 3

    # Reload from disk to verify persistence
    reloaded = FAISSVectorStore(index_path=index_path, chunks_path=chunks_path)
    assert reloaded.is_ready
    assert reloaded.total_vectors == 3

    retriever = SemanticRetriever(embedding_model=embedder, vector_store=reloaded, top_k=2)
    results = retriever.retrieve("How does RAG use FAISS?")
    assert len(results) == 2
    assert results[0].document_name == "rag.txt"
    assert results[0].page_number == 2

    # Remove doc3 and ensure it never appears in search results again
    removed = reloaded.remove_by_doc_id("doc3")
    assert removed == 1
    assert reloaded.total_vectors == 2

    results_after = retriever.retrieve("How does RAG use FAISS?")
    returned_names = [r.document_name for r in results_after]
    assert "rag.txt" not in returned_names
