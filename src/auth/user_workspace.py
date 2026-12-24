"""Per-user isolated filesystem & FAISS workspace builder."""

from __future__ import annotations

import shutil
from pathlib import Path

from config.settings import AppConfig, settings
from src.auth.auth_service import is_valid_user_id


def get_user_workspace_root(user_id: str, base_cfg: AppConfig = settings) -> Path:
    """Return the strictly isolated root directory for a validated user ID or Supabase UUID."""
    if not is_valid_user_id(user_id):
        raise PermissionError("Invalid user identifier.")
    users_base = (base_cfg.data_dir / "users").resolve()
    root = (users_base / user_id.strip().lower()).resolve()
    if users_base not in root.parents:
        raise PermissionError("Workspace path escape detected.")
    return root


def build_user_config(
    user_id: str,
    base_cfg: AppConfig = settings,
    *,
    top_k: int | None = None,
    min_similarity_score: float | None = None,
    chunk_size: int | None = None,
    chunk_overlap: int | None = None,
) -> AppConfig:
    """Build an isolated AppConfig storing every doc, registry, FAISS index & eval under user_id."""
    ws_root = get_user_workspace_root(user_id, base_cfg)
    cfg = AppConfig(
        app_name=base_cfg.app_name,
        app_subtitle=base_cfg.app_subtitle,
        base_dir=base_cfg.base_dir,
        data_dir=ws_root,
        documents_dir=ws_root / "documents",
        processed_dir=ws_root / "processed",
        evaluation_dir=ws_root / "evaluation",
        vector_db_dir=ws_root / "vector_db",
        sample_data_dir=base_cfg.sample_data_dir,
        allowed_extensions=base_cfg.allowed_extensions,
        max_file_size_mb=base_cfg.max_file_size_mb,
        chunk_size=int(chunk_size) if chunk_size is not None else int(base_cfg.chunk_size),
        chunk_overlap=int(chunk_overlap) if chunk_overlap is not None else int(base_cfg.chunk_overlap),
        embedding_model_name=base_cfg.embedding_model_name,
        top_k=int(top_k) if top_k is not None else int(base_cfg.top_k),
        min_similarity_score=float(min_similarity_score) if min_similarity_score is not None else float(base_cfg.min_similarity_score),
        ollama_base_url=base_cfg.ollama_base_url,
        ollama_model=base_cfg.ollama_model,
        ollama_timeout_seconds=base_cfg.ollama_timeout_seconds,
        llm_temperature=base_cfg.llm_temperature,
    )
    return cfg


def delete_user_workspace(user_id: str, base_cfg: AppConfig = settings) -> None:
    """Permanently delete a user's isolated documents, metadata, eval & FAISS directory."""
    ws_root = get_user_workspace_root(user_id, base_cfg)
    if ws_root.exists():
        shutil.rmtree(ws_root, ignore_errors=False)
