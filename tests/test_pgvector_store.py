"""Unit tests for PgVectorStore, in-memory PDF/TXT ingestion, jobs, re-indexing & RLS isolation.

Uses an in-memory fake Supabase client enforcing JWT user isolation, composite FK checks,
`documents.status` CHECK constraints, cascading chunk deletes, and the exact 5-argument
`match_document_chunks` RPC signature from `004_pgvector_cloud_rag.sql`.

Note: Live Supabase verification must still be run outside the offline sandbox against
your real project.
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from config.settings import AppConfig
from src.ingestion.document_loader import load_document_bytes
from src.rag.rag_pipeline import RAGPipeline
from src.vectorstore.faiss_store import VectorStoreError
from src.vectorstore.pgvector_store import PgVectorStore, _format_vector_literal

UUID_A = "11111111-1111-4111-8111-111111111111"
UUID_B = "22222222-2222-4222-8222-222222222222"
VALID_DOC_STATUSES = {"uploaded", "processing", "ready", "failed"}
EXPECTED_RPC_ARGS = {
    "query_embedding",
    "match_count",
    "min_similarity",
    "expected_model",
    "filter_document_ids",
}


class _Keyword384Embedder:
    """Deterministic 384-dim L2-normalized embedder matching all-MiniLM-L6-v2 contract."""

    model_name = "all-MiniLM-L6-v2"

    def _encode_one(self, text: str) -> np.ndarray:
        t = text.lower()
        vec = np.zeros(384, dtype=np.float32)
        keywords = ["rag", "pgvector", "retrieval", "neural", "backpropagation", "pdf", "chunk", "alpha", "beta", "secret"]
        for i, kw in enumerate(keywords):
            if kw in t:
                vec[i] = 1.0 + t.count(kw)
        if np.linalg.norm(vec) == 0:
            vec[383] = 1.0
        vec /= np.linalg.norm(vec)
        return vec

    def embed_texts(self, texts: list[str], batch_size: int = 32) -> np.ndarray:
        if not texts:
            return np.empty((0, 0), dtype=np.float32)
        return np.vstack([self._encode_one(t) for t in texts]).astype(np.float32)

    def embed_query(self, query: str) -> np.ndarray:
        return self.embed_texts([query])


class _FakeTable:
    def __init__(self, state: dict[str, Any], table_name: str, token: str | None) -> None:
        self._state = state
        self._table = table_name
        self._token = token
        self._op = "select"
        self._payload: Any = None
        self._filters: list[tuple[str, Any]] = []
        self._order_col: str | None = None
        self._order_desc: bool = False
        self._limit: int | None = None
        self._want_count: bool = False

    def select(self, *_args: Any, count: str | None = None, **_kwargs: Any) -> "_FakeTable":
        self._op = "select"
        self._want_count = count == "exact"
        return self

    def insert(self, payload: dict[str, Any] | list[dict[str, Any]]) -> "_FakeTable":
        self._op = "insert"
        self._payload = payload
        return self

    def update(self, payload: dict[str, Any]) -> "_FakeTable":
        self._op = "update"
        self._payload = payload
        return self

    def delete(self) -> "_FakeTable":
        self._op = "delete"
        return self

    def eq(self, col: str, val: Any) -> "_FakeTable":
        self._filters.append((col, val))
        return self

    def order(self, col: str, desc: bool = False) -> "_FakeTable":
        self._order_col = col
        self._order_desc = desc
        return self

    def limit(self, n: int) -> "_FakeTable":
        self._limit = int(n)
        return self

    def _active_uid(self) -> str:
        if not self._token or self._token not in self._state["token_to_user"]:
            raise RuntimeError("401 unauthorized")
        return self._state["token_to_user"][self._token]

    def _matches(self, row: dict[str, Any], uid: str) -> bool:
        return row.get("user_id") == uid and all(row.get(k) == v for k, v in self._filters)

    def _check_constraints(self, rec: dict[str, Any], uid: str) -> None:
        if rec.get("user_id") != uid:
            raise RuntimeError("new row violates row-level security policy")
        if self._table == "documents":
            if rec.get("status") not in VALID_DOC_STATUSES:
                raise RuntimeError(f"documents_status_check violated: {rec.get('status')}")
        if self._table in ("document_chunks", "document_processing_jobs"):
            doc_exists = any(
                d["id"] == rec.get("document_id") and d["user_id"] == uid
                for d in self._state["tables"]["documents"]
            )
            if not doc_exists:
                raise RuntimeError("foreign key constraint violation on (document_id, user_id)")
        if self._table == "document_chunks":
            for existing in self._state["tables"]["document_chunks"]:
                if existing["document_id"] == rec["document_id"] and existing["chunk_index"] == rec["chunk_index"]:
                    raise RuntimeError("duplicate key value violates unique constraint uq_chunks_doc_index")
        if self._table == "document_embeddings":
            if rec.get("embedding_dim") != 384:
                raise RuntimeError("embedding_dim check failed")
            chunk_exists = any(
                c["id"] == rec.get("chunk_id")
                and c["document_id"] == rec.get("document_id")
                and c["user_id"] == uid
                for c in self._state["tables"]["document_chunks"]
            )
            if not chunk_exists:
                raise RuntimeError("foreign key constraint violation on (chunk_id, document_id, user_id)")

    def execute(self) -> SimpleNamespace:
        uid = self._active_uid()
        rows = self._state["tables"].setdefault(self._table, [])
        if self._op == "select":
            matched = [dict(r) for r in rows if self._matches(r, uid)]
            if self._order_col:
                matched.sort(key=lambda r: r.get(self._order_col) or "", reverse=self._order_desc)
            total = len(matched)
            if self._limit is not None:
                matched = matched[: self._limit]
            return SimpleNamespace(data=matched, count=total if self._want_count else None)

        if self._op == "insert":
            if self._table == "document_embeddings" and self._state.get("fail_embeddings_insert"):
                raise RuntimeError("simulated embeddings insert failure")
            items = self._payload if isinstance(self._payload, list) else [self._payload]
            inserted = []
            for item in items:
                rec = dict(item)
                if self._table != "document_embeddings":
                    rec.setdefault("id", str(uuid.uuid4()))
                self._check_constraints(rec, uid)
                rows.append(rec)
                inserted.append(dict(rec))
            return SimpleNamespace(data=inserted)

        if self._op == "update":
            updated = []
            for r in rows:
                if self._matches(r, uid):
                    candidate = dict(r)
                    candidate.update(self._payload)
                    if self._table == "documents" and candidate.get("status") not in VALID_DOC_STATUSES:
                        raise RuntimeError(f"documents_status_check violated: {candidate.get('status')}")
                    r.update(self._payload)
                    updated.append(dict(r))
            return SimpleNamespace(data=updated)

        if self._op == "delete":
            removed = [r for r in rows if self._matches(r, uid)]
            kept = [r for r in rows if not self._matches(r, uid)]
            self._state["tables"][self._table] = kept
            # Mimic ON DELETE CASCADE from document_chunks -> document_embeddings
            if self._table == "document_chunks" and removed:
                removed_ids = {r["id"] for r in removed}
                self._state["tables"]["document_embeddings"] = [
                    e for e in self._state["tables"]["document_embeddings"] if e["chunk_id"] not in removed_ids
                ]
            return SimpleNamespace(data=removed)

        return SimpleNamespace(data=[])


class _FakeClient:
    def __init__(self, state: dict[str, Any], token: str | None) -> None:
        self._state = state
        self._token = token

    def table(self, name: str) -> _FakeTable:
        return _FakeTable(self._state, name, self._token)

    def rpc(self, fn_name: str, params: dict[str, Any]) -> SimpleNamespace:
        assert fn_name == "match_document_chunks"
        assert set(params.keys()) == EXPECTED_RPC_ARGS
        self._state["rpc_calls"].append((self._token, dict(params)))
        if self._state.get("fail_rpc"):
            raise RuntimeError("permission denied for function match_document_chunks")
        if not self._token or self._token not in self._state["token_to_user"]:
            raise RuntimeError("401 unauthorized")

        uid = self._state["token_to_user"][self._token]
        q_vec = np.asarray(json.loads(params["query_embedding"]), dtype=np.float32)
        k = max(1, min(int(params["match_count"]), 20))
        min_sim = float(params["min_similarity"])
        expected_model = params["expected_model"]
        filter_ids = params["filter_document_ids"]

        docs_by_id = {d["id"]: d for d in self._state["tables"]["documents"] if d["user_id"] == uid}
        chunks_by_id = {c["id"]: c for c in self._state["tables"]["document_chunks"] if c["user_id"] == uid}

        scored = []
        for emb in self._state["tables"]["document_embeddings"]:
            if emb["user_id"] != uid or emb["model_name"] != expected_model:
                continue
            doc = docs_by_id.get(emb["document_id"])
            chunk = chunks_by_id.get(emb["chunk_id"])
            if not doc or not chunk or doc.get("status") != "ready":
                continue
            if filter_ids is not None and doc["id"] not in filter_ids:
                continue
            e_vec = np.asarray(json.loads(emb["embedding"]), dtype=np.float32)
            sim = float(np.dot(q_vec, e_vec))
            if sim >= min_sim:
                scored.append(
                    {
                        "chunk_id": chunk["id"],
                        "document_id": doc["id"],
                        "document_name": doc["file_name"],
                        "file_type": doc["file_type"],
                        "chunk_code": chunk["chunk_code"],
                        "chunk_index": chunk["chunk_index"],
                        "page_number": chunk["page_number"],
                        "source_location": chunk["source_location"],
                        "content": chunk["content"],
                        "similarity": sim,
                    }
                )
        scored.sort(key=lambda r: r["similarity"], reverse=True)
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=scored[:k]))


def _make_state() -> dict[str, Any]:
    return {
        "token_to_user": {"jwt-a": UUID_A, "jwt-b": UUID_B},
        "tokens_used": [],
        "rpc_calls": [],
        "tables": {
            "documents": [],
            "document_processing_jobs": [],
            "document_chunks": [],
            "document_embeddings": [],
        },
    }


def _seed_doc(state: dict[str, Any], user_id: str, doc_id: str, file_name: str, file_type: str = "txt") -> None:
    state["tables"]["documents"].append(
        {
            "id": doc_id,
            "user_id": user_id,
            "file_name": file_name,
            "file_type": file_type,
            "storage_path": f"{user_id}/{file_name}",
            "file_size_bytes": 128,
            "status": "uploaded",
            "mime_type": None,
            "sha256_hash": None,
            "num_pages": 0,
            "num_chunks": 0,
            "error_message": None,
            "created_at": "2026-12-24T00:00:00Z",
            "updated_at": "2026-12-24T00:00:00Z",
        }
    )


def _build_minimal_pdf_bytes(text: str) -> bytes:
    """Create a minimal single-page valid PDF readable by pypdf."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n",
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n",
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 4 0 R >> >> /MediaBox [0 0 612 792] /Contents 5 0 R >>\nendobj\n",
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n",
        f"5 0 obj\n<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream\nendobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(out)


def _make_pipeline(tmp_path, state: dict[str, Any], user_id: str, token: str, batch_size: int = 2) -> RAGPipeline:
    def factory(tok: str | None) -> _FakeClient:
        state["tokens_used"].append(tok)
        return _FakeClient(state, tok)

    store = PgVectorStore(
        user_id=user_id,
        client_factory=factory,
        access_token=token,
        batch_size=batch_size,
    )
    cfg = AppConfig(
        data_dir=tmp_path / user_id,
        documents_dir=tmp_path / user_id / "docs",
        processed_dir=tmp_path / user_id / "proc",
        evaluation_dir=tmp_path / user_id / "eval",
        vector_db_dir=tmp_path / user_id / "vec",
        chunk_size=200,
        chunk_overlap=30,
    )
    return RAGPipeline(config=cfg, embedding_model=_Keyword384Embedder(), vector_store=store)


def test_pdf_and_txt_ingestion_jobs_and_rpc_retrieval(tmp_path) -> None:
    state = _make_state()
    doc_txt_id = str(uuid.uuid4())
    doc_pdf_id = str(uuid.uuid4())
    _seed_doc(state, UUID_A, doc_txt_id, "rag_notes.txt", "txt")
    _seed_doc(state, UUID_A, doc_pdf_id, "neural.pdf", "pdf")

    pipe_a = _make_pipeline(tmp_path, state, UUID_A, "jwt-a", batch_size=2)

    txt_bytes = (
        "RAG uses pgvector retrieval to ground answers in uploaded documents. "
        "Chunk alpha keeps retrieval accurate for PDF and TXT files. " * 4
    ).encode("utf-8")
    res_txt = pipe_a.ingest_document_to_pgvector(doc_txt_id, "rag_notes.txt", txt_bytes)
    assert res_txt.success and res_txt.num_chunks >= 2 and res_txt.num_pages == 1

    pdf_bytes = _build_minimal_pdf_bytes("Neural networks learn via backpropagation and gradients.")
    res_pdf = pipe_a.ingest_document_to_pgvector(doc_pdf_id, "neural.pdf", pdf_bytes)
    assert res_pdf.success and res_pdf.num_chunks >= 1 and res_pdf.num_pages == 1

    # Verify schema integrity & exact 384-dim embeddings
    doc_rows = {d["id"]: d for d in state["tables"]["documents"]}
    assert doc_rows[doc_txt_id]["status"] == "ready"
    assert doc_rows[doc_pdf_id]["status"] == "ready"
    assert doc_rows[doc_txt_id]["sha256_hash"] and len(doc_rows[doc_txt_id]["sha256_hash"]) == 64
    assert len(state["tables"]["document_chunks"]) == res_txt.num_chunks + res_pdf.num_chunks
    assert len(state["tables"]["document_embeddings"]) == len(state["tables"]["document_chunks"])
    assert all(e["embedding_dim"] == 384 and e["model_name"] == "all-MiniLM-L6-v2" for e in state["tables"]["document_embeddings"])
    assert all(j["stage"] == "ready" and j["progress"] == 1.0 for j in state["tables"]["document_processing_jobs"])

    # Retrieval via RPC respects top-K, metadata, and document filters
    chunks, sources, notice = pipe_a.retrieve_context("How does backpropagation work?", top_k=3)
    assert notice is None and chunks and chunks[0].document_name == "neural.pdf"
    assert sources and sources[0]["document_name"] == "neural.pdf"
    assert chunks[0].metadata["doc_id"] == doc_pdf_id

    # Filter restricts retrieval to the selected document ID only
    f_chunks, _, f_notice = pipe_a.retrieve_context(
        "backpropagation", top_k=3, filter_document_ids=[doc_txt_id]
    )
    assert f_notice is None and all(c.metadata["doc_id"] == doc_txt_id for c in f_chunks)

    # Empty filter list returns empty search results cleanly
    empty_chunks, _, empty_notice = pipe_a.retrieve_context("rag", filter_document_ids=[])
    assert empty_chunks == [] and empty_notice is not None

    # Impossible min_similarity returns empty cleanly
    hi_chunks, _, hi_notice = pipe_a.retrieve_context("rag", min_score=1.5)
    assert hi_chunks == [] and hi_notice is not None

    # Every call used User A's JWT (never None / service_role)
    assert all(tok == "jwt-a" for tok in state["tokens_used"])


def test_reindex_avoids_duplicates_and_duplicate_hash_skipped(tmp_path) -> None:
    state = _make_state()
    doc1 = str(uuid.uuid4())
    doc2 = str(uuid.uuid4())
    _seed_doc(state, UUID_A, doc1, "guide.txt", "txt")
    _seed_doc(state, UUID_A, doc2, "guide_copy.txt", "txt")

    pipe_a = _make_pipeline(tmp_path, state, UUID_A, "jwt-a", batch_size=2)
    payload = b"RAG retrieval with pgvector avoids duplicate chunks on reindex. " * 6

    r1 = pipe_a.ingest_document_to_pgvector(doc1, "guide.txt", payload)
    assert r1.success
    initial_chunks = len(state["tables"]["document_chunks"])
    initial_embs = len(state["tables"]["document_embeddings"])

    # Duplicate content under another doc ID is skipped
    r_dup = pipe_a.ingest_document_to_pgvector(doc2, "guide_copy.txt", payload)
    assert not r_dup.success and r_dup.status == "Duplicate"
    assert len(state["tables"]["document_chunks"]) == initial_chunks

    # Re-indexing same document replaces cleanly with ZERO duplicate rows & increments attempts
    r_re = pipe_a.ingest_document_to_pgvector(doc1, "guide.txt", payload, is_reindex=True)
    assert r_re.success
    assert len(state["tables"]["document_chunks"]) == initial_chunks
    assert len(state["tables"]["document_embeddings"]) == initial_embs
    jobs_doc1 = [j for j in state["tables"]["document_processing_jobs"] if j["document_id"] == doc1]
    assert len(jobs_doc1) == 2 and sorted(j["attempts"] for j in jobs_doc1) == [1, 2]


def test_two_user_isolation_and_jwt_enforcement(tmp_path) -> None:
    state = _make_state()
    doc_a = str(uuid.uuid4())
    doc_b = str(uuid.uuid4())
    _seed_doc(state, UUID_A, doc_a, "alice_secret.txt", "txt")
    _seed_doc(state, UUID_B, doc_b, "bob_secret.txt", "txt")

    pipe_a = _make_pipeline(tmp_path, state, UUID_A, "jwt-a")
    pipe_b = _make_pipeline(tmp_path, state, UUID_B, "jwt-b")

    assert pipe_a.ingest_document_to_pgvector(doc_a, "alice_secret.txt", b"Secret alpha data for Alice.").success
    assert pipe_b.ingest_document_to_pgvector(doc_b, "bob_secret.txt", b"Secret beta data for Bob.").success

    # User A cannot retrieve Bob's secret even with identical query or guessing Bob's UUID
    res_a, _, _ = pipe_a.retrieve_context("secret beta")
    assert all(c.metadata["doc_id"] == doc_a for c in res_a)
    res_a_guess, _, notice_guess = pipe_a.retrieve_context("secret beta", filter_document_ids=[doc_b])
    assert res_a_guess == [] and notice_guess is not None

    # User A cannot inspect or remove User B's chunks
    assert pipe_a.vector_store.get_chunks_by_doc_id(doc_b) == []
    assert pipe_a.vector_store.remove_by_doc_id(doc_b) == 0
    assert len(pipe_b.vector_store.get_chunks_by_doc_id(doc_b)) >= 1


def test_error_handling_rollback_and_dimension_validation(tmp_path) -> None:
    state = _make_state()
    doc_id = str(uuid.uuid4())
    _seed_doc(state, UUID_A, doc_id, "fail.txt", "txt")
    pipe_a = _make_pipeline(tmp_path, state, UUID_A, "jwt-a", batch_size=2)

    # 1. Invalid/corrupted PDF sets status='failed' and job stage='failed'
    bad_pdf_id = str(uuid.uuid4())
    _seed_doc(state, UUID_A, bad_pdf_id, "broken.pdf", "pdf")
    res_bad = pipe_a.ingest_document_to_pgvector(bad_pdf_id, "broken.pdf", b"not a real pdf")
    assert not res_bad.success and res_bad.status == "Failed"
    bad_row = next(d for d in state["tables"]["documents"] if d["id"] == bad_pdf_id)
    assert bad_row["status"] == "failed"

    # 2. Failure during embedding insert rolls back partial chunks cleanly
    state["fail_embeddings_insert"] = True
    res_rb = pipe_a.ingest_document_to_pgvector(doc_id, "fail.txt", b"RAG chunk test rollback. " * 6)
    state["fail_embeddings_insert"] = False
    assert not res_rb.success and res_rb.status == "Failed"
    assert state["tables"]["document_chunks"] == []
    assert state["tables"]["document_embeddings"] == []
    fail_row = next(d for d in state["tables"]["documents"] if d["id"] == doc_id)
    assert fail_row["status"] == "failed"
    fail_job = next(j for j in state["tables"]["document_processing_jobs"] if j["document_id"] == doc_id)
    assert fail_job["stage"] == "failed"

    # 3. Retry succeeds cleanly after transient failure
    res_retry = pipe_a.ingest_document_to_pgvector(doc_id, "fail.txt", b"RAG chunk test rollback. " * 6)
    assert res_retry.success and len(state["tables"]["document_chunks"]) >= 1

    # 4. Wrong vector dimension rejected before any DB write
    with pytest.raises(VectorStoreError, match="dimension mismatch"):
        _format_vector_literal(np.ones(128, dtype=np.float32), expected_dim=384)

    # 5. RPC error surfaces safely without leaking JWT token
    state["fail_rpc"] = True
    chunks, _, notice = pipe_a.retrieve_context("rag")
    assert chunks == [] and notice is not None and "jwt-a" not in notice
    assert "permission denied" in notice.lower()


def test_load_document_bytes_pdf_and_txt() -> None:
    pdf = load_document_bytes("sample.pdf", _build_minimal_pdf_bytes("Hello pgvector PDF"), doc_id="d1")
    assert len(pdf) == 1 and "pgvector" in pdf[0].text and pdf[0].metadata["page_number"] == 1
    txt = load_document_bytes("sample.txt", b"Hello pgvector TXT", doc_id="d2")
    assert len(txt) == 1 and "TXT" in txt[0].text and txt[0].metadata["file_type"] == "txt"
