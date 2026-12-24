"""Centralized configuration loaded from environment variables with sensible defaults."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

# Base project directory (document-qa-assistant/)
BASE_DIR: Path = Path(__file__).resolve().parent.parent

# Load .env if present before reading environment variables
load_dotenv(BASE_DIR / ".env")

# Optional persistent volume root for cloud/Docker deployments
DATA_ROOT: Path = Path(os.getenv("DOCURAG_DATA_DIR", str(BASE_DIR))).resolve()


@dataclass
class AppConfig:
    """Application settings with environment-variable overrides."""

    # Application info
    app_name: str = "NexaDocs"
    app_subtitle: str = "Your documents. Your knowledge. Intelligently connected."

    # Paths
    base_dir: Path = BASE_DIR
    data_dir: Path = DATA_ROOT / "data"
    documents_dir: Path = DATA_ROOT / "data" / "documents"
    processed_dir: Path = DATA_ROOT / "data" / "processed"
    evaluation_dir: Path = DATA_ROOT / "data" / "evaluation"
    vector_db_dir: Path = DATA_ROOT / "vector_db"
    sample_data_dir: Path = BASE_DIR / "sample_data"

    # Metadata & index files
    registry_file: Path = field(init=False)
    faiss_index_file: Path = field(init=False)
    chunks_store_file: Path = field(init=False)
    evaluation_results_file: Path = field(init=False)

    # Document ingestion & chunking defaults
    allowed_extensions: tuple[str, ...] = (".pdf", ".txt")
    max_file_size_mb: int = int(os.getenv("MAX_FILE_SIZE_MB", "50"))
    chunk_size: int = int(os.getenv("CHUNK_SIZE", "650"))
    chunk_overlap: int = int(os.getenv("CHUNK_OVERLAP", "120"))

    # Embedding model (local sentence-transformers)
    embedding_model_name: str = os.getenv(
        "EMBEDDING_MODEL_NAME", "all-MiniLM-L6-v2"
    )
    embedding_dimension: int = int(os.getenv("EMBEDDING_DIMENSION", "384"))

    # Vector store backend: auto | pgvector | faiss
    # ("auto" uses Supabase pgvector when Supabase Auth is active, otherwise local FAISS)
    vector_backend: str = os.getenv("VECTOR_BACKEND", "auto").strip().lower()

    # Retrieval defaults
    top_k: int = int(os.getenv("TOP_K", "4"))
    min_similarity_score: float = float(os.getenv("MIN_SIMILARITY_SCORE", "0.0"))

    # LLM provider selector: auto | gemini | ollama
    # ("auto" uses Gemini Free Tier when GEMINI_API_KEY is set, otherwise local Ollama)
    llm_backend: str = os.getenv("LLM_BACKEND", "auto").strip().lower()

    # Cloud LLM (Google Gemini Free Tier via official google-genai SDK)
    # Note: GEMINI_API_KEY is read dynamically from st.secrets / env — never stored on AppConfig.
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
    gemini_timeout_seconds: int = int(os.getenv("GEMINI_TIMEOUT_SECONDS", "60"))
    gemini_max_output_tokens: int = int(os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "1024"))

    # Local LLM (Ollama fallback)
    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
    ollama_timeout_seconds: int = int(os.getenv("OLLAMA_TIMEOUT_SECONDS", "120"))
    llm_temperature: float = float(os.getenv("LLM_TEMPERATURE", "0.1"))

    def __post_init__(self) -> None:
        self.registry_file = self.processed_dir / "document_registry.json"
        self.faiss_index_file = self.vector_db_dir / "index.faiss"
        self.chunks_store_file = self.vector_db_dir / "chunks.json"
        self.evaluation_results_file = self.evaluation_dir / "evaluation_results.json"
        self.ensure_directories()

    def ensure_directories(self) -> None:
        """Create required runtime directories if they do not exist."""
        for directory in (
            self.documents_dir,
            self.processed_dir,
            self.evaluation_dir,
            self.vector_db_dir,
            self.sample_data_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)


# Singleton default configuration instance
settings = AppConfig()
