"""Supabase PostgreSQL + pgvector store scoped strictly to the authenticated user's JWT.

Matches live schema created by `supabase/migrations/004_pgvector_cloud_rag.sql`:
- `public.documents` (status CHECK: uploaded | processing | ready | failed)
- `public.document_processing_jobs`
- `public.document_chunks`
- `public.document_embeddings` (384-dim `extensions.vector(384)`, cosine HNSW)
- RPC `public.match_document_chunks(query_embedding, match_count, min_similarity, expected_model, filter_document_ids)`

Security invariants:
- NEVER uses a service-role key or bypasses RLS.
- Creates a fresh uncached Supabase client per call using the authenticated user's JWT.
- NEVER logs JWT tokens, API keys, or raw authorization headers.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Callable, Sequence

import numpy as np

from config.settings import settings
from src.auth.auth_service import is_valid_user_id
from src.ingestion.text_splitter import DocumentChunk
from src.utils.file_utils import format_file_size
from src.utils.logger import get_logger
from src.vectorstore.faiss_store import VectorStoreError
from supabase_client import create_supabase_client

logger = get_logger("nexadocs.pgvector")

_VALID_DOCUMENT_STATUSES = frozenset({"uploaded", "processing", "ready", "failed"})
_VALID_JOB_STAGES = frozenset(
    {
        "queued",
        "validating",
        "uploading",
        "extracting",
        "chunking",
        "embedding",
        "indexing",
        "ready",
        "failed",
        "duplicate",
    }
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _extract_attr(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _estimate_tokens(text: str) -> int:
    if not text:
        return 0
    return max(1, int(len(text.split()) * 1.3))


def _format_vector_literal(vec: np.ndarray, expected_dim: int = 384) -> str:
    """Validate, L2-normalize, and format a float32 vector as a pgvector literal string."""
    arr = np.asarray(vec, dtype=np.float32).reshape(-1)
    if arr.shape[0] != expected_dim:
        raise VectorStoreError(
            f"Embedding dimension mismatch: pgvector expects {expected_dim}, got {arr.shape[0]}."
        )
    if not np.all(np.isfinite(arr)):
        raise VectorStoreError("Embedding contains NaN or infinite values.")
    norm = float(np.linalg.norm(arr))
    if norm <= 0.0:
        raise VectorStoreError("Embedding vector has zero norm and cannot be normalized.")
    arr = arr / norm
    return "[" + ",".join(f"{float(v):.7f}" for v in arr) + "]"


def _classify_pgvector_error(exc: Exception, action: str) -> str:
    low = str(exc or "").lower()
    if any(t in low for t in ("row-level security", "permission denied", "unauthorized", "forbidden", "401", "403")):
        return f"Permission denied while trying to {action}. Please verify your session and Supabase RLS policies."
    if any(t in low for t in ("does not exist", "could not find", "pgrst202", "pgrst205", "42883", "42p01")):
        return f"Required Supabase pgvector table or RPC is missing while trying to {action}."
    if any(t in low for t in ("connect", "timeout", "timed out", "network", "unreachable", "ssl")):
        return f"Network error reaching Supabase while trying to {action}. Please retry."
    if any(t in low for t in ("duplicate key", "unique constraint", "23505")):
        return f"Duplicate record detected while trying to {action}."
    if any(t in low for t in ("dimensions", "expected 384")):
        return f"Embedding dimension mismatch while trying to {action} (expected 384)."
    return f"Database error while trying to {action}. Please retry."


class PgVectorStore:
    """RLS-enforced Supabase pgvector store for chunks, embeddings, jobs, and RPC retrieval."""

    backend_name: str = "pgvector"

    def __init__(
        self,
        user_id: str,
        *,
        model_name: str = settings.embedding_model_name,
        dimension: int = settings.embedding_dimension,
        client_factory: Callable[[str | None], Any] = create_supabase_client,
        token_provider: Callable[[], str | None] | None = None,
        access_token: str | None = None,
        batch_size: int = 50,
    ) -> None:
        if not is_valid_user_id(user_id):
            raise PermissionError("Invalid authenticated user identifier.")
        self.user_id = str(user_id)
        self.model_name = str(model_name or "all-MiniLM-L6-v2").strip()
        self.dimension = int(dimension)
        self._client_factory = client_factory
        self._token_provider = token_provider
        self._explicit_token = access_token
        self.batch_size = max(1, int(batch_size))

    def _client(self, access_token: str | None = None) -> Any:
        tok = access_token or self._explicit_token or (self._token_provider() if self._token_provider else None)
        if not tok:
            raise PermissionError("Missing authenticated user session token.")
        return self._client_factory(tok)

    def load(self) -> bool:
        """No-op for interface parity with FAISSVectorStore (pgvector is always remote/live)."""
        return True

    def _count_rows(self, table_name: str, *, extra_eq: dict[str, Any] | None = None, access_token: str | None = None) -> int:
        client = self._client(access_token)
        q = client.table(table_name).select("id" if table_name != "document_embeddings" else "chunk_id", count="exact").eq("user_id", self.user_id)
        if extra_eq:
            for col, val in extra_eq.items():
                q = q.eq(col, val)
        resp = q.limit(1).execute()
        cnt = _extract_attr(resp, "count")
        if cnt is not None:
            return int(cnt)
        rows = _extract_attr(resp, "data") or []
        return len(rows)

    def get_status(self, access_token: str | None = None) -> dict[str, Any]:
        """Return live per-user pgvector counts without downloading chunk text or vectors."""
        try:
            total_chunks = self._count_rows("document_chunks", access_token=access_token)
            total_vectors = self._count_rows(
                "document_embeddings",
                extra_eq={"model_name": self.model_name},
                access_token=access_token,
            )
            ready_docs = self._count_rows(
                "documents",
                extra_eq={"status": "ready"},
                access_token=access_token,
            )
            return {
                "ready": ready_docs > 0 and total_vectors > 0,
                "total_vectors": total_vectors,
                "total_chunks": total_chunks,
                "unique_documents": ready_docs,
                "dimension": self.dimension,
                "index_exists": True,
                "index_path": "supabase://pgvector/document_embeddings",
                "backend": "pgvector",
            }
        except Exception as exc:
            logger.warning("PgVector get_status failed: %s", type(exc).__name__)
            return {
                "ready": False,
                "total_vectors": 0,
                "total_chunks": 0,
                "unique_documents": 0,
                "dimension": self.dimension,
                "index_exists": False,
                "index_path": "supabase://pgvector/document_embeddings",
                "backend": "pgvector",
                "error": _classify_pgvector_error(exc, "read vector store status"),
            }

    @property
    def is_ready(self) -> bool:
        """Return True when the authenticated user has at least one ready indexed document."""
        return bool(self.get_status().get("ready", False))

    @property
    def total_vectors(self) -> int:
        return int(self.get_status().get("total_vectors", 0))

    # ------------------------------------------------------------------
    # Documents Metadata & Processing Job Tracking
    # ------------------------------------------------------------------
    def list_documents(self, access_token: str | None = None) -> list[dict[str, Any]]:
        """List authenticated user's documents normalized for the existing NexaDocs UI."""
        try:
            client = self._client(access_token)
            resp = (
                client.table("documents")
                .select(
                    "id, user_id, file_name, file_type, storage_path, file_size_bytes, "
                    "status, mime_type, sha256_hash, num_pages, num_chunks, error_message, "
                    "created_at, updated_at"
                )
                .eq("user_id", self.user_id)
                .order("created_at", desc=True)
                .execute()
            )
            rows = _extract_attr(resp, "data") or []
            out: list[dict[str, Any]] = []
            for r in rows:
                if str(r.get("user_id")) != self.user_id:
                    continue
                size_b = int(r.get("file_size_bytes") or 0)
                status = str(r.get("status") or "uploaded")
                ui_status = "Successfully indexed" if status == "ready" else status.capitalize()
                out.append(
                    {
                        "doc_id": str(r.get("id") or ""),
                        "id": str(r.get("id") or ""),
                        "user_id": self.user_id,
                        "filename": str(r.get("file_name") or ""),
                        "file_name": str(r.get("file_name") or ""),
                        "file_type": str(r.get("file_type") or "").lower(),
                        "storage_path": str(r.get("storage_path") or ""),
                        "file_size_bytes": size_b,
                        "file_size_display": format_file_size(size_b),
                        "sha256_hash": r.get("sha256_hash"),
                        "mime_type": r.get("mime_type"),
                        "num_pages": int(r.get("num_pages") or 0),
                        "num_chunks": int(r.get("num_chunks") or 0),
                        "status": ui_status,
                        "raw_status": status,
                        "error_message": r.get("error_message"),
                        "upload_date": str(r.get("created_at") or ""),
                        "updated_at": str(r.get("updated_at") or ""),
                    }
                )
            return out
        except Exception as exc:
            logger.warning("PgVector list_documents failed: %s", type(exc).__name__)
            return []

    def find_document_by_hash(
        self,
        sha256_hash: str,
        *,
        exclude_doc_id: str | None = None,
        access_token: str | None = None,
    ) -> dict[str, Any] | None:
        """Return an existing ready/processing document belonging to this user with the same SHA-256."""
        digest = (sha256_hash or "").strip().lower()
        if not digest:
            return None
        try:
            client = self._client(access_token)
            resp = (
                client.table("documents")
                .select("id, user_id, file_name, status, num_pages, num_chunks, sha256_hash")
                .eq("user_id", self.user_id)
                .eq("sha256_hash", digest)
                .execute()
            )
            rows = _extract_attr(resp, "data") or []
            for r in rows:
                if str(r.get("user_id")) != self.user_id:
                    continue
                if exclude_doc_id and str(r.get("id")) == str(exclude_doc_id):
                    continue
                if str(r.get("status") or "") != "failed":
                    return dict(r)
            return None
        except Exception as exc:
            logger.warning("PgVector find_document_by_hash failed: %s", type(exc).__name__)
            return None

    def update_document_metadata(
        self,
        document_id: str,
        *,
        status: str | None = None,
        mime_type: str | None = None,
        sha256_hash: str | None = None,
        num_pages: int | None = None,
        num_chunks: int | None = None,
        error_message: str | None = "__unset__",
        access_token: str | None = None,
    ) -> None:
        """Update allowed columns on `public.documents` without violating the status CHECK constraint."""
        payload: dict[str, Any] = {"updated_at": _utc_now_iso()}
        if status is not None:
            if status not in _VALID_DOCUMENT_STATUSES:
                raise ValueError(f"Invalid document status '{status}'. Allowed: {sorted(_VALID_DOCUMENT_STATUSES)}")
            payload["status"] = status
        if mime_type is not None:
            payload["mime_type"] = str(mime_type)
        if sha256_hash is not None:
            payload["sha256_hash"] = str(sha256_hash).lower()
        if num_pages is not None:
            payload["num_pages"] = max(0, int(num_pages))
        if num_chunks is not None:
            payload["num_chunks"] = max(0, int(num_chunks))
        if error_message != "__unset__":
            payload["error_message"] = error_message

        try:
            client = self._client(access_token)
            (
                client.table("documents")
                .update(payload)
                .eq("id", document_id)
                .eq("user_id", self.user_id)
                .execute()
            )
        except Exception as exc:
            logger.warning("PgVector update_document_metadata failed: %s", type(exc).__name__)
            raise VectorStoreError(_classify_pgvector_error(exc, "update document metadata")) from exc

    def start_processing_job(
        self,
        document_id: str,
        *,
        stage: str = "queued",
        progress: float = 0.0,
        access_token: str | None = None,
    ) -> str | None:
        """Create a row in `public.document_processing_jobs` tracking ingestion progress."""
        safe_stage = stage if stage in _VALID_JOB_STAGES else "queued"
        now = _utc_now_iso()
        attempts = 1
        try:
            client = self._client(access_token)
            prev = (
                client.table("document_processing_jobs")
                .select("attempts")
                .eq("document_id", document_id)
                .eq("user_id", self.user_id)
                .order("created_at", desc=True)
                .limit(1)
                .execute()
            )
            prev_rows = _extract_attr(prev, "data") or []
            if prev_rows:
                attempts = int(prev_rows[0].get("attempts") or 0) + 1

            resp = client.table("document_processing_jobs").insert(
                {
                    "document_id": document_id,
                    "user_id": self.user_id,
                    "stage": safe_stage,
                    "progress": min(max(float(progress), 0.0), 1.0),
                    "attempts": attempts,
                    "started_at": now,
                    "created_at": now,
                    "updated_at": now,
                }
            ).execute()
            rows = _extract_attr(resp, "data") or []
            return str(rows[0]["id"]) if rows and rows[0].get("id") else None
        except Exception as exc:
            logger.warning("PgVector start_processing_job failed: %s", type(exc).__name__)
            return None

    def update_processing_job(
        self,
        job_id: str | None,
        *,
        stage: str,
        progress: float,
        error_summary: str | None = None,
        completed: bool = False,
        access_token: str | None = None,
    ) -> None:
        if not job_id:
            return
        safe_stage = stage if stage in _VALID_JOB_STAGES else "queued"
        now = _utc_now_iso()
        payload: dict[str, Any] = {
            "stage": safe_stage,
            "progress": min(max(float(progress), 0.0), 1.0),
            "updated_at": now,
        }
        if error_summary is not None:
            payload["error_summary"] = str(error_summary)[:1000]
        if completed:
            payload["completed_at"] = now
        try:
            client = self._client(access_token)
            (
                client.table("document_processing_jobs")
                .update(payload)
                .eq("id", job_id)
                .eq("user_id", self.user_id)
                .execute()
            )
        except Exception as exc:
            logger.warning("PgVector update_processing_job failed: %s", type(exc).__name__)

    def get_latest_processing_job(self, document_id: str, access_token: str | None = None) -> dict[str, Any] | None:
        try:
            client = self._client(access_token)
            resp = (
                client.table("document_processing_jobs")
                .select("id, document_id, stage, progress, attempts, error_summary, started_at, completed_at, updated_at")
                .eq("document_id", document_id)
                .eq("user_id", self.user_id)
                .order("created_at", desc=True)
                .limit(1)
                .execute()
            )
            rows = _extract_attr(resp, "data") or []
            return dict(rows[0]) if rows else None
        except Exception:
            return None

    # ------------------------------------------------------------------
    # Chunk & Embedding Persistence (Idempotent Re-indexing + Rollback)
    # ------------------------------------------------------------------
    def replace_document_chunks_and_embeddings(
        self,
        document_id: str,
        chunks: list[DocumentChunk],
        embeddings: np.ndarray,
        *,
        model_name: str | None = None,
        access_token: str | None = None,
    ) -> int:
        """Replace all chunks & embeddings for one document cleanly (zero duplicates).

        Deletes any existing chunks (cascading embeddings), inserts new chunks in batches,
        and inserts matching 384-dim embeddings in batches. Rolls back partial chunks on error.
        """
        if not document_id:
            raise VectorStoreError("Missing document_id for pgvector indexing.")
        if not chunks:
            raise VectorStoreError("Cannot index an empty chunk list.")

        vectors = np.asarray(embeddings, dtype=np.float32)
        if vectors.ndim != 2 or vectors.shape[0] != len(chunks):
            raise VectorStoreError(
                f"Embeddings shape {vectors.shape} does not match {len(chunks)} chunks."
            )
        if vectors.shape[1] != self.dimension:
            raise VectorStoreError(
                f"Embedding dimension mismatch: pgvector expects {self.dimension}, got {vectors.shape[1]}."
            )

        # Validate & serialize every vector BEFORE mutating the database
        vec_literals = [_format_vector_literal(vectors[i], expected_dim=self.dimension) for i in range(len(chunks))]
        active_model = str(model_name or self.model_name).strip() or "all-MiniLM-L6-v2"
        client = self._client(access_token)

        # 1. Remove previous chunks for this document (ON DELETE CASCADE cleans embeddings)
        try:
            (
                client.table("document_chunks")
                .delete()
                .eq("document_id", document_id)
                .eq("user_id", self.user_id)
                .execute()
            )
        except Exception as exc:
            logger.warning("PgVector cleanup before re-index failed: %s", type(exc).__name__)
            raise VectorStoreError(_classify_pgvector_error(exc, "clear existing document chunks")) from exc

        # 2. Insert new chunks & matching embeddings in batches (rollback on any failure)
        try:
            inserted_chunk_ids: dict[int, str] = {}
            chunk_rows: list[dict[str, Any]] = []
            for idx, ch in enumerate(chunks):
                raw_page = ch.metadata.get("page_number")
                page_num = int(raw_page) if raw_page is not None and int(raw_page) >= 1 else None
                chunk_rows.append(
                    {
                        "document_id": document_id,
                        "user_id": self.user_id,
                        "chunk_code": str(ch.chunk_id or f"c{idx + 1}"),
                        "chunk_index": idx,
                        "page_number": page_num,
                        "source_location": str(ch.metadata.get("source_location") or ""),
                        "content": ch.text,
                        "token_estimate": _estimate_tokens(ch.text),
                    }
                )

            for start in range(0, len(chunk_rows), self.batch_size):
                batch = chunk_rows[start : start + self.batch_size]
                resp = client.table("document_chunks").insert(batch).execute()
                rows = _extract_attr(resp, "data") or []
                if len(rows) != len(batch):
                    raise VectorStoreError("Incomplete chunk batch returned by Supabase.")
                for row in rows:
                    c_idx = int(row["chunk_index"])
                    inserted_chunk_ids[c_idx] = str(row["id"])

            emb_rows: list[dict[str, Any]] = []
            for idx in range(len(chunks)):
                cid = inserted_chunk_ids.get(idx)
                if not cid:
                    raise VectorStoreError(f"Missing chunk UUID for chunk_index={idx}.")
                emb_rows.append(
                    {
                        "chunk_id": cid,
                        "document_id": document_id,
                        "user_id": self.user_id,
                        "model_name": active_model,
                        "embedding_dim": self.dimension,
                        "embedding": vec_literals[idx],
                    }
                )

            for start in range(0, len(emb_rows), self.batch_size):
                batch = emb_rows[start : start + self.batch_size]
                client.table("document_embeddings").insert(batch).execute()

            return len(chunks)
        except Exception as exc:
            logger.warning("PgVector batch insert failed; rolling back chunks for %s: %s", document_id, type(exc).__name__)
            try:
                (
                    client.table("document_chunks")
                    .delete()
                    .eq("document_id", document_id)
                    .eq("user_id", self.user_id)
                    .execute()
                )
            except Exception as rb_exc:
                logger.error("PgVector chunk rollback failed: %s", type(rb_exc).__name__)
            if isinstance(exc, VectorStoreError):
                raise
            raise VectorStoreError(_classify_pgvector_error(exc, "store chunks and embeddings")) from exc

    # ------------------------------------------------------------------
    # Retrieval via `public.match_document_chunks` RPC
    # ------------------------------------------------------------------
    def search(
        self,
        query_embedding: np.ndarray,
        top_k: int = settings.top_k,
        min_score: float = settings.min_similarity_score,
        *,
        expected_model: str | None = None,
        filter_document_ids: Sequence[str] | None = None,
        access_token: str | None = None,
    ) -> list[tuple[DocumentChunk, float]]:
        """Retrieve top-K chunks belonging strictly to the authenticated user via Supabase RPC."""
        if top_k <= 0:
            return []

        vec_literal = _format_vector_literal(query_embedding, expected_dim=self.dimension)
        k = max(1, min(int(top_k), 20))
        model = str(expected_model or self.model_name).strip() or "all-MiniLM-L6-v2"

        filter_ids: list[str] | None = None
        if filter_document_ids is not None:
            filter_ids = [str(d).strip() for d in filter_document_ids if str(d).strip()]
            if not filter_ids:
                # Explicit empty filter intentionally returns zero results
                return []

        params: dict[str, Any] = {
            "query_embedding": vec_literal,
            "match_count": k,
            "min_similarity": float(min_score),
            "expected_model": model,
            "filter_document_ids": filter_ids,
        }

        try:
            client = self._client(access_token)
            resp = client.rpc("match_document_chunks", params).execute()
            rows = _extract_attr(resp, "data") or []
        except Exception as exc:
            logger.warning("Supabase match_document_chunks RPC failed: %s", type(exc).__name__)
            raise VectorStoreError(_classify_pgvector_error(exc, "search vector database")) from exc

        results: list[tuple[DocumentChunk, float]] = []
        for row in rows:
            content = str(row.get("content") or "")
            if not content:
                continue
            doc_id = str(row.get("document_id") or "")
            doc_name = str(row.get("document_name") or "Unknown document")
            page_num = row.get("page_number")
            chunk_code = str(row.get("chunk_code") or row.get("chunk_id") or "")
            source_loc = str(
                row.get("source_location")
                or (f"{doc_name} | Page {page_num}" if page_num is not None else doc_name)
            )
            similarity = float(row.get("similarity") or 0.0)
            chunk = DocumentChunk(
                chunk_id=chunk_code,
                text=content,
                metadata={
                    "chunk_uuid": str(row.get("chunk_id") or ""),
                    "chunk_id": chunk_code,
                    "chunk_index": row.get("chunk_index"),
                    "doc_id": doc_id,
                    "document_id": doc_id,
                    "document_name": doc_name,
                    "file_type": str(row.get("file_type") or ""),
                    "page_number": int(page_num) if page_num is not None else None,
                    "source_location": source_loc,
                },
            )
            results.append((chunk, similarity))
        return results

    def get_chunks_by_doc_id(self, doc_id: str, access_token: str | None = None) -> list[DocumentChunk]:
        """Return stored chunks for one document owned by the authenticated user."""
        if not doc_id:
            return []
        try:
            client = self._client(access_token)
            resp = (
                client.table("document_chunks")
                .select("id, document_id, chunk_code, chunk_index, page_number, source_location, content")
                .eq("document_id", doc_id)
                .eq("user_id", self.user_id)
                .order("chunk_index", desc=False)
                .execute()
            )
            rows = _extract_attr(resp, "data") or []
            return [
                DocumentChunk(
                    chunk_id=str(r.get("chunk_code") or r.get("id") or ""),
                    text=str(r.get("content") or ""),
                    metadata={
                        "chunk_uuid": str(r.get("id") or ""),
                        "doc_id": str(r.get("document_id") or ""),
                        "chunk_index": r.get("chunk_index"),
                        "page_number": r.get("page_number"),
                        "source_location": str(r.get("source_location") or ""),
                    },
                )
                for r in rows
            ]
        except Exception as exc:
            logger.warning("PgVector get_chunks_by_doc_id failed: %s", type(exc).__name__)
            return []

    def remove_by_doc_id(self, doc_id: str, access_token: str | None = None) -> int:
        """Delete chunks for one document owned by this user (cascade deletes embeddings)."""
        if not doc_id:
            return 0
        try:
            client = self._client(access_token)
            resp = (
                client.table("document_chunks")
                .delete()
                .eq("document_id", doc_id)
                .eq("user_id", self.user_id)
                .execute()
            )
            rows = _extract_attr(resp, "data") or []
            return len(rows)
        except Exception as exc:
            logger.warning("PgVector remove_by_doc_id failed: %s", type(exc).__name__)
            raise VectorStoreError(_classify_pgvector_error(exc, "remove document chunks")) from exc

    def clear(self, access_token: str | None = None) -> None:
        """Delete all chunks (and cascaded embeddings) owned by this authenticated user."""
        try:
            client = self._client(access_token)
            client.table("document_chunks").delete().eq("user_id", self.user_id).execute()
        except Exception as exc:
            logger.warning("PgVector clear failed: %s", type(exc).__name__)
            raise VectorStoreError(_classify_pgvector_error(exc, "clear user vector store")) from exc
