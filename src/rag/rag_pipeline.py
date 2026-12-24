"""Unified end-to-end RAG pipeline for ingestion, indexing, management, and Q&A."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from config.settings import AppConfig, settings
from src.embeddings.embedding_model import EmbeddingModel, EmbeddingModelError
from src.ingestion.document_loader import DocumentLoadError, load_document, load_document_bytes
from src.ingestion.text_splitter import split_documents
from src.llm.gemini_client import GeminiClient, GeminiError, GeminiStatus, resolve_llm_backend
from src.llm.ollama_client import OllamaClient, OllamaError, OllamaStatus
from src.llm.prompt_templates import SYSTEM_PROMPT, build_rag_prompt
from src.retrieval.retriever import RetrievedChunk, SemanticRetriever
from src.utils.file_utils import (
    DocumentRegistry,
    compute_sha256,
    format_file_size,
    sanitize_filename,
    utc_now_iso,
    validate_uploaded_file,
)
from src.utils.logger import get_logger
from src.vectorstore.faiss_store import FAISSVectorStore, VectorStoreError

logger = get_logger(__name__)


@dataclass
class IngestionResult:
    """Outcome of ingesting a single document."""

    success: bool
    doc_id: str | None
    filename: str
    status: str  # "Successfully indexed" | "Failed" | "Duplicate"
    num_chunks: int = 0
    num_pages: int = 0
    message: str = ""
    duplicate_of: str | None = None


@dataclass
class RAGResponse:
    """Structured answer returned by the RAG pipeline."""

    question: str
    answer: str
    sources: list[dict[str, Any]] = field(default_factory=list)
    retrieved_chunks: list[RetrievedChunk] = field(default_factory=list)
    llm_error: str | None = None
    has_context: bool = False
    model_name: str = ""


class RAGPipeline:
    """Coordinates document ingestion, FAISS indexing, semantic retrieval, and Ollama Q&A."""

    def __init__(
        self,
        config: AppConfig = settings,
        embedding_model: EmbeddingModel | None = None,
        vector_store: FAISSVectorStore | None = None,
        ollama_client: OllamaClient | None = None,
        registry: DocumentRegistry | None = None,
        llm_client: Any = None,
    ) -> None:
        self.config = config
        self.config.ensure_directories()

        self.registry = registry or DocumentRegistry(config.registry_file)
        self.embedding_model = embedding_model or EmbeddingModel(config.embedding_model_name)
        self.vector_store: Any = vector_store or FAISSVectorStore(
            index_path=config.faiss_index_file,
            chunks_path=config.chunks_store_file,
        )
        self.is_pgvector = getattr(self.vector_store, "backend_name", "faiss") == "pgvector"
        self.retriever = SemanticRetriever(
            embedding_model=self.embedding_model,
            vector_store=self.vector_store,
            top_k=config.top_k,
            min_score=config.min_similarity_score,
        )
        self.ollama_client = ollama_client or OllamaClient(
            base_url=config.ollama_base_url,
            model=config.ollama_model,
            timeout=config.ollama_timeout_seconds,
            temperature=config.llm_temperature,
        )
        if llm_client is not None:
            self.llm_client: Any = llm_client
            self.llm_provider: str = str(getattr(llm_client, "provider", "ollama"))
        elif ollama_client is not None:
            # Explicit caller override (e.g., existing tests injecting stub OllamaClient)
            self.llm_client = ollama_client
            self.llm_provider = str(getattr(ollama_client, "provider", "ollama"))
        elif resolve_llm_backend(config.llm_backend) == "gemini":
            self.llm_client = GeminiClient(
                model=config.gemini_model,
                timeout=config.gemini_timeout_seconds,
                temperature=config.llm_temperature,
                max_output_tokens=config.gemini_max_output_tokens,
            )
            self.llm_provider = "gemini"
        else:
            self.llm_client = self.ollama_client
            self.llm_provider = "ollama"

    def update_settings(
        self,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
        top_k: int | None = None,
        min_similarity_score: float | None = None,
        ollama_model: str | None = None,
        ollama_base_url: str | None = None,
        llm_temperature: float | None = None,
    ) -> None:
        """Dynamically update runtime RAG parameters."""
        if chunk_size is not None:
            self.config.chunk_size = int(chunk_size)
        if chunk_overlap is not None:
            self.config.chunk_overlap = int(chunk_overlap)
        if top_k is not None:
            self.config.top_k = int(top_k)
            self.retriever.top_k = int(top_k)
        if min_similarity_score is not None:
            self.config.min_similarity_score = float(min_similarity_score)
            self.retriever.min_score = float(min_similarity_score)
        if ollama_model is not None:
            self.config.ollama_model = ollama_model.strip()
            self.ollama_client.model = ollama_model.strip()
        if ollama_base_url is not None:
            url = ollama_base_url.strip().rstrip("/")
            self.config.ollama_base_url = url
            self.ollama_client.base_url = url
        if llm_temperature is not None:
            self.config.llm_temperature = float(llm_temperature)
            self.ollama_client.temperature = float(llm_temperature)
            if hasattr(self.llm_client, "temperature"):
                self.llm_client.temperature = float(llm_temperature)

    def ingest_bytes(
        self,
        filename: str,
        file_bytes: bytes,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
        progress_callback: Callable[[str, float], None] | None = None,
    ) -> IngestionResult:
        """Validate, save, extract, chunk, embed, and index an uploaded document."""

        def report(stage: str, pct: float) -> None:
            if progress_callback is not None:
                progress_callback(stage, pct)

        report("Validating file...", 0.05)
        is_valid, reason = validate_uploaded_file(
            filename=filename,
            file_bytes=file_bytes,
            allowed_extensions=self.config.allowed_extensions,
            max_size_mb=self.config.max_file_size_mb,
        )
        if not is_valid:
            return IngestionResult(
                success=False,
                doc_id=None,
                filename=filename,
                status="Failed",
                message=reason,
            )

        file_hash = compute_sha256(file_bytes)
        existing = self.registry.find_by_hash(file_hash)
        if existing is not None:
            return IngestionResult(
                success=False,
                doc_id=existing.get("doc_id"),
                filename=filename,
                status="Duplicate",
                num_chunks=int(existing.get("num_chunks", 0)),
                num_pages=int(existing.get("num_pages", 0)),
                message=(
                    f"Duplicate document detected. Identical content is already indexed as "
                    f"'{existing.get('filename')}'."
                ),
                duplicate_of=existing.get("filename"),
            )

        doc_id = f"doc_{uuid.uuid4().hex[:10]}"
        safe_name = sanitize_filename(filename)
        stored_path = self.config.documents_dir / f"{doc_id}_{safe_name}"

        c_size = chunk_size if chunk_size is not None else self.config.chunk_size
        c_overlap = chunk_overlap if chunk_overlap is not None else self.config.chunk_overlap

        record: dict[str, Any] = {
            "doc_id": doc_id,
            "filename": filename,
            "stored_filename": stored_path.name,
            "stored_path": str(stored_path),
            "file_type": Path(filename).suffix.lower().lstrip("."),
            "file_size_bytes": len(file_bytes),
            "file_size_display": format_file_size(len(file_bytes)),
            "file_hash": file_hash,
            "status": "Processing",
            "upload_date": utc_now_iso(),
            "num_pages": 0,
            "num_chunks": 0,
            "chunk_size": c_size,
            "chunk_overlap": c_overlap,
            "error_message": None,
        }
        self.registry.upsert(doc_id, record)

        try:
            report("Saving document locally...", 0.15)
            stored_path.write_bytes(file_bytes)

            report("Extracting text...", 0.30)
            loaded_docs = load_document(stored_path, doc_id=doc_id, display_name=filename)
            num_pages = max(
                (int(d.metadata.get("total_pages", 1)) for d in loaded_docs),
                default=len(loaded_docs),
            )

            report("Cleaning and splitting text into chunks...", 0.50)
            chunks = split_documents(loaded_docs, chunk_size=c_size, chunk_overlap=c_overlap)
            if not chunks:
                raise DocumentLoadError(f"No usable text chunks could be created from '{filename}'.")

            report(f"Generating embeddings for {len(chunks)} chunks...", 0.72)
            embeddings = self.embedding_model.embed_texts([c.text for c in chunks])

            report("Storing embeddings in FAISS index...", 0.90)
            self.vector_store.add_chunks(chunks, embeddings)

            record.update(
                {
                    "status": "Successfully indexed",
                    "num_pages": num_pages,
                    "num_chunks": len(chunks),
                    "error_message": None,
                }
            )
            self.registry.upsert(doc_id, record)
            report("Completed", 1.0)

            return IngestionResult(
                success=True,
                doc_id=doc_id,
                filename=filename,
                status="Successfully indexed",
                num_chunks=len(chunks),
                num_pages=num_pages,
                message=f"Indexed {len(chunks)} chunk(s) across {num_pages} page(s).",
            )

        except (DocumentLoadError, EmbeddingModelError, VectorStoreError, ValueError, OSError) as exc:
            logger.error("Failed to ingest '%s': %s", filename, exc)
            if stored_path.exists():
                try:
                    stored_path.unlink()
                except OSError:
                    pass
            record.update({"status": "Failed", "error_message": str(exc)})
            self.registry.upsert(doc_id, record)
            return IngestionResult(
                success=False,
                doc_id=doc_id,
                filename=filename,
                status="Failed",
                message=str(exc),
            )

    def ingest_document_to_pgvector(
        self,
        document_id: str,
        filename: str,
        file_bytes: bytes,
        *,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
        progress_callback: Callable[[str, float], None] | None = None,
        is_reindex: bool = False,
    ) -> IngestionResult:
        """Process PDF/TXT bytes in memory and index chunks + 384-dim embeddings into Supabase pgvector.

        Tracks granular stages in `document_processing_jobs` while keeping `documents.status`
        strictly within the live CHECK constraint (`uploaded`, `processing`, `ready`, `failed`).
        """
        if not self.is_pgvector:
            return self.ingest_bytes(filename, file_bytes, chunk_size, chunk_overlap, progress_callback)

        def report(stage: str, pct: float) -> None:
            if progress_callback is not None:
                progress_callback(stage, pct)

        report("Validating file...", 0.05)
        is_valid, reason = validate_uploaded_file(
            filename=filename,
            file_bytes=file_bytes,
            allowed_extensions=self.config.allowed_extensions,
            max_size_mb=self.config.max_file_size_mb,
        )
        if not is_valid:
            try:
                self.vector_store.update_document_metadata(document_id, status="failed", error_message=reason)
            except VectorStoreError:
                pass
            return IngestionResult(
                success=False,
                doc_id=document_id,
                filename=filename,
                status="Failed",
                message=reason,
            )

        file_hash = compute_sha256(file_bytes)
        ext = Path(filename).suffix.lower()
        mime_type = "application/pdf" if ext == ".pdf" else "text/plain"
        c_size = int(chunk_size if chunk_size is not None else self.config.chunk_size)
        c_overlap = int(chunk_overlap if chunk_overlap is not None else self.config.chunk_overlap)

        if not is_reindex:
            dup = self.vector_store.find_document_by_hash(file_hash, exclude_doc_id=document_id)
            if dup is not None:
                msg = (
                    f"Duplicate document detected. Identical content is already indexed as "
                    f"'{dup.get('file_name')}'."
                )
                return IngestionResult(
                    success=False,
                    doc_id=str(dup.get("id") or document_id),
                    filename=filename,
                    status="Duplicate",
                    num_chunks=int(dup.get("num_chunks") or 0),
                    num_pages=int(dup.get("num_pages") or 0),
                    message=msg,
                    duplicate_of=str(dup.get("file_name") or ""),
                )

        job_id = self.vector_store.start_processing_job(document_id, stage="validating", progress=0.10)
        try:
            self.vector_store.update_document_metadata(
                document_id,
                status="processing",
                mime_type=mime_type,
                sha256_hash=file_hash,
                error_message=None,
            )

            report("Extracting content...", 0.25)
            self.vector_store.update_processing_job(job_id, stage="extracting", progress=0.25)
            loaded_docs = load_document_bytes(filename=filename, file_bytes=file_bytes, doc_id=document_id)
            num_pages = max(
                (int(d.metadata.get("total_pages", 1)) for d in loaded_docs),
                default=len(loaded_docs),
            )

            report("Splitting text into chunks...", 0.45)
            self.vector_store.update_processing_job(job_id, stage="chunking", progress=0.45)
            chunks = split_documents(loaded_docs, chunk_size=c_size, chunk_overlap=c_overlap)
            if not chunks:
                raise DocumentLoadError(f"No usable text chunks could be created from '{filename}'.")

            report(f"Generating embeddings for {len(chunks)} chunks...", 0.70)
            self.vector_store.update_processing_job(job_id, stage="embedding", progress=0.70)
            embeddings = self.embedding_model.embed_texts([c.text for c in chunks])

            report("Indexing chunks and embeddings in pgvector...", 0.90)
            self.vector_store.update_processing_job(job_id, stage="indexing", progress=0.90)
            indexed_count = self.vector_store.replace_document_chunks_and_embeddings(
                document_id=document_id,
                chunks=chunks,
                embeddings=embeddings,
                model_name=self.embedding_model.model_name,
            )

            self.vector_store.update_document_metadata(
                document_id,
                status="ready",
                mime_type=mime_type,
                sha256_hash=file_hash,
                num_pages=num_pages,
                num_chunks=indexed_count,
                error_message=None,
            )
            self.vector_store.update_processing_job(job_id, stage="ready", progress=1.0, completed=True)
            report("Completed", 1.0)

            return IngestionResult(
                success=True,
                doc_id=document_id,
                filename=filename,
                status="Successfully indexed",
                num_chunks=indexed_count,
                num_pages=num_pages,
                message=f"Indexed {indexed_count} chunk(s) across {num_pages} page(s) in Supabase pgvector.",
            )
        except (DocumentLoadError, EmbeddingModelError, VectorStoreError, ValueError, PermissionError) as exc:
            err_msg = str(exc)
            logger.error("Failed to index '%s' into pgvector: %s", filename, type(exc).__name__)
            try:
                self.vector_store.update_document_metadata(
                    document_id,
                    status="failed",
                    num_chunks=0,
                    error_message=err_msg[:500],
                )
            except VectorStoreError:
                pass
            self.vector_store.update_processing_job(
                job_id,
                stage="failed",
                progress=0.0,
                error_summary=err_msg[:500],
                completed=True,
            )
            return IngestionResult(
                success=False,
                doc_id=document_id,
                filename=filename,
                status="Failed",
                message=err_msg,
            )

    def ingest_file(
        self,
        file_path: str | Path,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
    ) -> IngestionResult:
        """Ingest a document directly from a local filesystem path."""
        path = Path(file_path)
        if not path.exists():
            return IngestionResult(
                success=False,
                doc_id=None,
                filename=path.name,
                status="Failed",
                message=f"File not found: {path}",
            )
        return self.ingest_bytes(
            filename=path.name,
            file_bytes=path.read_bytes(),
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )

    def remove_document(self, doc_id: str) -> tuple[bool, str]:
        """Delete a document from the active store (pgvector chunks or local registry/disk/FAISS)."""
        if self.is_pgvector:
            removed_chunks = self.vector_store.remove_by_doc_id(doc_id)
            return True, f"Removed {removed_chunks} chunk(s) and embeddings from Supabase pgvector."

        record = self.registry.get(doc_id)
        if record is None:
            return False, f"Document '{doc_id}' not found."

        removed_chunks = self.vector_store.remove_by_doc_id(doc_id)
        stored_path = Path(record.get("stored_path", ""))
        if stored_path.exists() and stored_path.is_file():
            try:
                stored_path.unlink()
            except OSError as exc:
                logger.warning("Could not delete stored file %s: %s", stored_path, exc)

        self.registry.remove(doc_id)
        return (
            True,
            f"Removed '{record.get('filename')}' ({removed_chunks} chunk(s) removed from FAISS).",
        )

    def list_documents(self) -> list[dict[str, Any]]:
        """Return all registered documents sorted newest-first."""
        if self.is_pgvector:
            return self.vector_store.list_documents()
        return self.registry.list_all()

    def clear_knowledge_base(self) -> None:
        """Remove all documents from active vector store (and local disk in FAISS mode)."""
        if self.is_pgvector:
            self.vector_store.clear()
            return
        for record in self.registry.list_all():
            stored_path = Path(record.get("stored_path", ""))
            if stored_path.exists() and stored_path.is_file():
                try:
                    stored_path.unlink()
                except OSError:
                    pass
        self.registry.clear()
        self.vector_store.clear()

    def get_dashboard_stats(self) -> dict[str, Any]:
        """Return live metrics for the dashboard overview."""
        docs = self.list_documents()
        indexed_docs = [d for d in docs if d.get("status") == "Successfully indexed"]
        failed_docs = [d for d in docs if d.get("status") in ("Failed", "failed")]
        vs_status = self.vector_store.get_status()
        active_model = str(getattr(self.llm_client, "model", self.config.ollama_model))
        return {
            "total_documents": len(docs),
            "indexed_documents": len(indexed_docs),
            "failed_documents": len(failed_docs),
            "total_chunks": vs_status["total_chunks"],
            "vector_db_ready": vs_status["ready"],
            "vector_db_dimension": vs_status["dimension"],
            "vector_backend": "pgvector" if self.is_pgvector else "faiss",
            "embedding_model": self.config.embedding_model_name,
            "llm_provider": self.llm_provider,
            "llm_model": active_model,
            "ollama_model": active_model,
            "ollama_base_url": self.config.ollama_base_url,
            "chunk_size": self.config.chunk_size,
            "chunk_overlap": self.config.chunk_overlap,
            "top_k": self.config.top_k,
        }

    def check_llm_status(self) -> OllamaStatus | GeminiStatus:
        """Check availability of the active LLM provider (Gemini Free Tier or local Ollama)."""
        return self.llm_client.check_status()

    def check_ollama_status(self) -> OllamaStatus | GeminiStatus:
        """Backward-compatible alias delegating to the active LLM provider health check."""
        return self.check_llm_status()

    def refresh_from_disk(self) -> None:
        """Reload document registry and FAISS vector store state from disk."""
        if self.is_pgvector:
            return
        self.registry._records = self.registry._load()
        self.vector_store.load()

    def retrieve_context(
        self,
        question: str,
        top_k: int | None = None,
        min_score: float | None = None,
        filter_document_ids: Sequence[str] | None = None,
    ) -> tuple[list[RetrievedChunk], list[dict[str, Any]], str | None]:
        """Retrieve relevant chunks and deduplicated sources without calling the LLM.

        Returns (retrieved_chunks, sources, error_or_notice_message).
        """
        cleaned_q = (question or "").strip()
        if not cleaned_q:
            return [], [], "Please enter a non-empty question."
        if not self.is_pgvector and not self.vector_store.is_ready:
            return (
                [],
                [],
                "No documents are currently indexed in the knowledge base. "
                "Please upload and index PDF or TXT documents first.",
            )
        try:
            retrieved = self.retriever.retrieve(
                cleaned_q,
                top_k=top_k,
                min_score=min_score,
                filter_document_ids=filter_document_ids,
            )
        except (EmbeddingModelError, VectorStoreError, PermissionError) as exc:
            return [], [], f"Retrieval error: {exc}"
        if not retrieved:
            return (
                [],
                [],
                "I could not find relevant information for this question in the uploaded documents.",
            )
        return retrieved, _deduplicate_sources(retrieved), None

    def stream_answer(
        self,
        question: str,
        retrieved_chunks: list[RetrievedChunk],
    ):
        """Yield answer tokens progressively from the active LLM (Gemini Free Tier or Ollama)."""
        prompt = build_rag_prompt((question or "").strip(), retrieved_chunks)
        return self.llm_client.generate_stream(prompt=prompt, system_prompt=SYSTEM_PROMPT)

    def ask(
        self,
        question: str,
        top_k: int | None = None,
        min_score: float | None = None,
        filter_document_ids: Sequence[str] | None = None,
    ) -> RAGResponse:
        """Answer a user question using semantic retrieval + active LLM provider."""
        cleaned_q = (question or "").strip()
        active_model = str(getattr(self.llm_client, "model", self.config.ollama_model))
        if not cleaned_q:
            return RAGResponse(
                question="",
                answer="Please enter a non-empty question.",
                has_context=False,
                model_name=active_model,
            )

        if not self.is_pgvector and not self.vector_store.is_ready:
            return RAGResponse(
                question=cleaned_q,
                answer=(
                    "No documents are currently indexed in the knowledge base. "
                    "Please upload and index PDF or TXT documents first."
                ),
                has_context=False,
                model_name=active_model,
            )

        try:
            retrieved = self.retriever.retrieve(
                cleaned_q,
                top_k=top_k,
                min_score=min_score,
                filter_document_ids=filter_document_ids,
            )
        except (EmbeddingModelError, VectorStoreError, PermissionError) as exc:
            return RAGResponse(
                question=cleaned_q,
                answer=f"Retrieval error: {exc}",
                has_context=False,
                llm_error=str(exc),
                model_name=active_model,
            )

        if not retrieved:
            return RAGResponse(
                question=cleaned_q,
                answer=(
                    "I could not find relevant information for this question in the "
                    "uploaded documents."
                ),
                has_context=False,
                model_name=active_model,
            )

        sources = _deduplicate_sources(retrieved)
        prompt = build_rag_prompt(cleaned_q, retrieved)

        try:
            answer = self.llm_client.generate(prompt=prompt, system_prompt=SYSTEM_PROMPT)
            return RAGResponse(
                question=cleaned_q,
                answer=answer,
                sources=sources,
                retrieved_chunks=retrieved,
                has_context=True,
                model_name=active_model,
            )
        except (OllamaError, GeminiError) as exc:
            provider_label = "Google Gemini (Free Tier)" if self.llm_provider == "gemini" else "Local LLM (Ollama)"
            logger.warning("%s error during answer generation: %s", provider_label, type(exc).__name__)
            return RAGResponse(
                question=cleaned_q,
                answer=(
                    f"⚠️ {provider_label} is unavailable: {exc}\n\n"
                    "Relevant document chunks were still retrieved below so you can inspect "
                    "the source context directly."
                ),
                sources=sources,
                retrieved_chunks=retrieved,
                llm_error=str(exc),
                has_context=True,
                model_name=active_model,
            )


def _deduplicate_sources(chunks: list[RetrievedChunk]) -> list[dict[str, Any]]:
    """Build a concise, deduplicated list of cited sources sorted by highest score."""
    seen: dict[tuple[str, int | None], dict[str, Any]] = {}
    for chunk in chunks:
        key = (chunk.document_name, chunk.page_number)
        if key not in seen or chunk.score > seen[key]["best_score"]:
            seen[key] = {
                "document_name": chunk.document_name,
                "page_number": chunk.page_number,
                "best_score": round(chunk.score, 4),
            }
    return sorted(seen.values(), key=lambda s: s["best_score"], reverse=True)
