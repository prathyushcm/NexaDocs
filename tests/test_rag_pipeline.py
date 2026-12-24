"""End-to-end tests for RAGPipeline: ingestion, deduplication, Q&A, errors, and deletion."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from config.settings import AppConfig
from src.evaluation.evaluator import RAGEvaluator
from src.evaluation.test_dataset import EvaluationQuestion
from src.llm.ollama_client import OllamaError
from src.rag.rag_pipeline import RAGPipeline


class _StubEmbedder:
    model_name = "stub-embedder"

    def _vec(self, text: str) -> np.ndarray:
        t = text.lower()
        v = np.array(
            [
                float(t.count("supervised") + t.count("unsupervised") + t.count("reinforcement") + 0.1),
                float(t.count("faiss") + t.count("rag") + t.count("chunk") + 0.1),
                float(t.count("tokenization") + t.count("subword") + 0.1),
            ],
            dtype=np.float32,
        )
        return v / np.linalg.norm(v)

    def embed_texts(self, texts, batch_size=32) -> np.ndarray:
        return np.vstack([self._vec(t) for t in texts]).astype(np.float32)

    def embed_query(self, query: str) -> np.ndarray:
        return self._vec(query).reshape(1, -1)


class _StubOllamaOK:
    model = "stub-llm"
    base_url = "http://localhost:11434"
    temperature = 0.1

    def generate(self, prompt: str, system_prompt: str = "", temperature=None) -> str:
        if "mars" in prompt.lower():
            return "I could not find this information in the provided documents."
        return "According to Source 1, the three main types are supervised, unsupervised, and reinforcement learning."


class _StubOllamaOffline:
    model = "missing-llm"
    base_url = "http://localhost:11434"
    temperature = 0.1

    def generate(self, prompt: str, system_prompt: str = "", temperature=None) -> str:
        raise OllamaError("Cannot connect to Ollama at http://localhost:11434.")


def _make_config(tmp_path: Path) -> AppConfig:
    return AppConfig(
        base_dir=tmp_path,
        data_dir=tmp_path / "data",
        documents_dir=tmp_path / "data" / "documents",
        processed_dir=tmp_path / "data" / "processed",
        evaluation_dir=tmp_path / "data" / "evaluation",
        vector_db_dir=tmp_path / "vector_db",
        sample_data_dir=tmp_path / "sample_data",
    )


def test_rag_pipeline_full_flow(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    pipeline = RAGPipeline(
        config=cfg,
        embedding_model=_StubEmbedder(),
        ollama_client=_StubOllamaOK(),
    )

    # 1. Asking before indexing returns graceful message
    empty_resp = pipeline.ask("What are the types of machine learning?")
    assert not empty_resp.has_context
    assert "No documents" in empty_resp.answer

    # 2. Ingest a valid TXT document
    content = (
        "The three main types of machine learning are supervised learning, "
        "unsupervised learning, and reinforcement learning."
    ).encode("utf-8")
    res = pipeline.ingest_bytes("ml_intro.txt", content)
    assert res.success is True
    assert res.status == "Successfully indexed"
    assert res.num_chunks >= 1

    # 3. Duplicate upload is skipped cleanly
    dup = pipeline.ingest_bytes("ml_intro_copy.txt", content)
    assert dup.success is False
    assert dup.status == "Duplicate"

    # 4. Ask a question and verify answer + source attribution
    answer = pipeline.ask("What are the three types of machine learning?")
    assert answer.has_context is True
    assert answer.llm_error is None
    assert "supervised" in answer.answer.lower()
    assert answer.sources[0]["document_name"] == "ml_intro.txt"

    # 5. Evaluate with RAGEvaluator
    evaluator = RAGEvaluator(pipeline, results_path=cfg.evaluation_results_file)
    report = evaluator.evaluate_all(
        questions=[
            EvaluationQuestion(
                question_id="T1",
                question="What are the three types of machine learning?",
                expected_answer="Supervised, unsupervised, and reinforcement learning.",
                expected_source="ml_intro.txt",
                key_terms=["supervised", "unsupervised", "reinforcement"],
            ),
            EvaluationQuestion(
                question_id="T2",
                question="What is the capital of Mars?",
                expected_answer="Not available in the provided documents.",
                expected_source="",
                key_terms=["not find"],
                category="negative",
            ),
        ]
    )
    assert report["summary"]["retrieval_hit_rate"] == 1.0
    assert report["summary"]["status_counts"]["Pass"] == 2

    # 6. Remove document and verify vector store is empty
    ok, _ = pipeline.remove_document(res.doc_id)
    assert ok is True
    assert pipeline.vector_store.total_vectors == 0


def test_rag_pipeline_handles_ollama_offline(tmp_path: Path) -> None:
    cfg = _make_config(tmp_path)
    pipeline = RAGPipeline(
        config=cfg,
        embedding_model=_StubEmbedder(),
        ollama_client=_StubOllamaOffline(),
    )
    pipeline.ingest_bytes(
        "rag.txt",
        b"RAG uses FAISS for fast similarity search over chunks.",
    )
    resp = pipeline.ask("How does RAG use FAISS?")
    assert resp.llm_error is not None
    assert resp.has_context is True
    assert len(resp.retrieved_chunks) >= 1
    assert "Ollama" in resp.answer
