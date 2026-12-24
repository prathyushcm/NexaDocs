"""Mocked unit tests for Google Gemini Free-Tier client & RAG integration.

Zero network calls and zero paid API calls are made by these tests.
"""

from __future__ import annotations

import uuid
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from config.settings import AppConfig
from src.llm.gemini_client import (
    DEFAULT_FREE_TIER_MODEL,
    FREE_TIER_FLASH_MODELS,
    GeminiClient,
    GeminiError,
    resolve_llm_backend,
    validate_free_tier_model,
)
from src.rag.rag_pipeline import RAGPipeline
from tests.test_pgvector_store import (
    UUID_A,
    _Keyword384Embedder,
    _make_state,
    _seed_doc,
    _FakeClient as _FakeSupabaseClient,
)
from src.vectorstore.pgvector_store import PgVectorStore

FAKE_KEY = "mock-gemini-key-for-unit-tests-only"


class _FakeAPIError(Exception):
    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


class _FakeGeminiModels:
    def __init__(self, state: dict[str, Any]) -> None:
        self._state = state

    def list(self) -> list[SimpleNamespace]:
        if self._state.get("list_error"):
            raise self._state["list_error"]
        return [
            SimpleNamespace(name=n, supported_actions=["generateContent"])
            for n in self._state.get("models", [f"models/{DEFAULT_FREE_TIER_MODEL}", "models/gemini-3.8-flash"])
        ]

    def generate_content(self, *, model: str, contents: str, config: Any) -> SimpleNamespace:
        self._state["last_call"] = {"model": model, "contents": contents, "config": config}
        if self._state.get("gen_error"):
            raise self._state["gen_error"]
        return SimpleNamespace(text=self._state.get("reply", "Answer citing [Source 1: rag_guide.txt, Page 1]."))

    def generate_content_stream(self, *, model: str, contents: str, config: Any):
        self._state["last_stream_call"] = {"model": model, "contents": contents, "config": config}
        if self._state.get("stream_error"):
            raise self._state["stream_error"]
        for part in self._state.get("stream_parts", ["RAG retrieves ", "pgvector chunks ", "[Source 1]."]):
            yield SimpleNamespace(text=part)


def _make_gemini(state: dict[str, Any], *, model: str = DEFAULT_FREE_TIER_MODEL, api_key: str = FAKE_KEY) -> GeminiClient:
    return GeminiClient(
        model=model,
        api_key_provider=lambda: api_key,
        client_factory=lambda _key, _timeout: SimpleNamespace(models=_FakeGeminiModels(state)),
    )


def test_resolve_llm_backend(monkeypatch: pytest.MonkeyPatch) -> None:
    import src.llm.gemini_client as gc

    monkeypatch.setattr(gc, "is_gemini_configured", lambda: False)
    assert resolve_llm_backend("ollama") == "ollama"
    assert resolve_llm_backend("gemini") == "gemini"
    assert resolve_llm_backend("auto") == "ollama"
    monkeypatch.setattr(gc, "is_gemini_configured", lambda: True)
    assert resolve_llm_backend("auto") == "gemini"
    assert resolve_llm_backend("ollama") == "ollama"


def test_free_tier_model_allowlist_and_no_paid_fallback() -> None:
    for m in FREE_TIER_FLASH_MODELS:
        assert validate_free_tier_model(m) == m
        assert validate_free_tier_model(f"models/{m}") == m

    for forbidden in ("gemini-3.1-pro", "gemini-4-carbon", "gemini-4-neon", "gemini-2.0-flash", "gemini-2.5-flash", "gpt-4o"):
        with pytest.raises(GeminiError, match="never silently switch to a paid model"):
            validate_free_tier_model(forbidden)

    client = _make_gemini({}, model="gemini-3.1-pro")
    status = client.check_status()
    assert not status.running and not status.model_available
    assert "never silently switch" in status.message
    with pytest.raises(GeminiError):
        client.generate("Hello")


def test_missing_api_key_and_vertexai_disabled() -> None:
    client = _make_gemini({}, api_key="")
    st = client.check_status()
    assert not st.running and "GEMINI_API_KEY" in st.message
    with pytest.raises(GeminiError, match="GEMINI_API_KEY"):
        client.generate("Hello")

    src = (Path(__file__).resolve().parent.parent / "src/llm/gemini_client.py").read_text(encoding="utf-8")
    assert "vertexai=False" in src
    assert "AIzaSy" not in src


def test_check_status_and_generate_and_stream() -> None:
    state: dict[str, Any] = {}
    client = _make_gemini(state)
    status = client.check_status()
    assert status.running and status.model_available
    assert status.selected_model == DEFAULT_FREE_TIER_MODEL

    # Model missing from live API list reported honestly
    state_missing: dict[str, Any] = {"models": ["models/gemini-3.8-flash"]}
    st2 = _make_gemini(state_missing, model=DEFAULT_FREE_TIER_MODEL).check_status()
    assert st2.running and not st2.model_available
    assert "gemini-3.8-flash" in st2.message

    text = client.generate("Summarize RAG", system_prompt="SYS")
    assert "[Source 1" in text
    assert state["last_call"]["model"] == DEFAULT_FREE_TIER_MODEL
    assert state["last_call"]["config"]["system_instruction"] == "SYS"

    pieces = list(client.generate_stream("Summarize RAG", system_prompt="SYS"))
    assert "".join(pieces) == "RAG retrieves pgvector chunks [Source 1]."
    assert state["last_stream_call"]["config"]["max_output_tokens"] > 0


@pytest.mark.parametrize(
    ("exc", "expected_phrase"),
    [
        (_FakeAPIError(f"429 RESOURCE_EXHAUSTED quota exceeded key={FAKE_KEY}", code=429), "quota"),
        (_FakeAPIError(f"401 API_KEY_INVALID bad key {FAKE_KEY}", code=401), "invalid"),
        (_FakeAPIError("404 NOT_FOUND model deprecated", code=404), "unavailable"),
        (RuntimeError("Request timed out after deadline"), "timed out"),
        (RuntimeError("Network DNS failure connecting"), "network"),
    ],
)
def test_error_classification_and_key_redaction(exc: Exception, expected_phrase: str) -> None:
    client = _make_gemini({"gen_error": exc})
    with pytest.raises(GeminiError) as err_info:
        client.generate("Test prompt")
    msg = str(err_info.value)
    assert expected_phrase in msg.lower()
    assert FAKE_KEY not in msg


def test_rag_pipeline_pgvector_with_mocked_gemini_preserves_citations(tmp_path: Path) -> None:
    sb_state = _make_state()
    doc_id = str(uuid.uuid4())
    _seed_doc(sb_state, UUID_A, doc_id, "rag_guide.txt", "txt")

    pg_store = PgVectorStore(
        user_id=UUID_A,
        client_factory=lambda tok: _FakeSupabaseClient(sb_state, tok),
        access_token="jwt-a",
    )
    gem_state: dict[str, Any] = {
        "reply": "RAG retrieves chunks from pgvector and grounds answers in [Source 1: rag_guide.txt, Page 1]."
    }
    gem_client = _make_gemini(gem_state)

    cfg = AppConfig(
        data_dir=tmp_path / "u",
        documents_dir=tmp_path / "u/docs",
        processed_dir=tmp_path / "u/proc",
        evaluation_dir=tmp_path / "u/eval",
        vector_db_dir=tmp_path / "u/vec",
        llm_backend="gemini",
        gemini_model=DEFAULT_FREE_TIER_MODEL,
    )
    pipeline = RAGPipeline(
        config=cfg,
        embedding_model=_Keyword384Embedder(),
        vector_store=pg_store,
        llm_client=gem_client,
    )
    assert pipeline.llm_provider == "gemini"
    assert pipeline.get_dashboard_stats()["llm_provider"] == "gemini"

    ing = pipeline.ingest_document_to_pgvector(
        doc_id, "rag_guide.txt", b"RAG uses pgvector retrieval to answer questions accurately."
    )
    assert ing.success

    resp = pipeline.ask("How does RAG retrieve information?")
    assert resp.llm_error is None
    assert "Source 1" in resp.answer
    assert resp.sources and resp.sources[0]["document_name"] == "rag_guide.txt"
    assert resp.retrieved_chunks and resp.retrieved_chunks[0].page_number == 1
    assert "<untrusted_document_context>" in gem_state["last_call"]["contents"]
    assert "rag_guide.txt" in gem_state["last_call"]["contents"]

    # Quota exhaustion degrades gracefully while still returning pgvector retrieved chunks
    gem_state["gen_error"] = _FakeAPIError("429 RESOURCE_EXHAUSTED", code=429)
    resp_q = pipeline.ask("How does RAG retrieve information?")
    assert resp_q.llm_error is not None and "quota" in resp_q.llm_error.lower()
    assert resp_q.sources and resp_q.retrieved_chunks
