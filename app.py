"""NexaDocs — Multi-User Intelligent Document Workspace.

Tagline: "Your documents. Your knowledge. Intelligently connected."

Strict Approved Palette:
- Luxury Gold: #C6A15B  | Rich Gold: #A98543
- Warm White:  #FFFFFF  | Soft White: #FAFAF8
- Light Grey:  #E8E7E3  | Medium Grey: #B8B6B0
- Charcoal:    #191919  | Deep Black: #101010

Architecture:
- Separate Public Landing Page, dedicated Sign In page, dedicated Create Account page,
  and dedicated About / Help Center / How to Use / Privacy Policy / Terms / Contact pages.
- Unobstructed native Streamlit drag-and-drop `st.file_uploader` paired with a 3D-inspired
  Digital Document Vault transfer stage driven by real backend ingestion stages.
- Interactive 7-step cross-page Product Tour that navigates actual sidebar pages,
  highlights the active nav item and target UI section, and persists completion per user.
- Preserves SQLite scrypt auth, per-user isolated FAISS/registry/docs/chat/eval workspaces,
  single shared EmbeddingModel, fixed left sidebar (no desktop collapse button), and
  interactive pull-cord hanging pendant lamp theme controller.
"""

from __future__ import annotations

import html
import json
import time
import traceback
from pathlib import Path
from typing import Any

import streamlit as st
import streamlit.components.v1 as components

from config.settings import settings
from src.auth.auth_service import AuthService, UserProfile
from src.auth.supabase_auth_service import SupabaseAuthService
from src.auth.user_workspace import build_user_config, delete_user_workspace
from src.storage.supabase_document_store import SupabaseDocumentStore
from supabase_client import is_supabase_configured
from src.ui.pages_info import (
    INFO_PAGES,
    PRIVACY_POLICY_VERSION,
    render_footer as _render_footer_ui,
    render_info_page as _render_info_page_ui,
)
from src.utils.file_utils import format_file_size
from src.utils.logger import get_logger

logger = get_logger("nexadocs.ui")

# ---------------------------------------------------------------------------
# Page Configuration & Pull-Cord Lamp Custom Component
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="NexaDocs — Intelligent Document Workspace",
    page_icon="◈",
    layout="wide",
    initial_sidebar_state="expanded",
)

_PULL_LAMP_DIR = Path(__file__).resolve().parent / "components" / "pull_lamp"
_pull_lamp = components.declare_component("docurag_pull_lamp", path=str(_PULL_LAMP_DIR))

_DEFAULT_PREFS: dict[str, Any] = {
    "chunk_size": int(settings.chunk_size),
    "chunk_overlap": int(settings.chunk_overlap),
    "top_k": int(settings.top_k),
    "min_similarity_score": float(settings.min_similarity_score),
}

NAV_PAGES: list[tuple[str, str, str]] = [
    ("Dashboard", "Dashboard", ":material/dashboard:"),
    ("Chat Workspace", "Chat Workspace", ":material/forum:"),
    ("Documents", "Documents", ":material/description:"),
    ("Knowledge Base", "Knowledge Base", ":material/database:"),
    ("Evaluation", "Evaluation", ":material/bar_chart:"),
    ("Settings", "Settings", ":material/settings:"),
]

# 7-step interactive cross-page guided tour matching user specification verbatim
_TOUR_STEPS: list[dict[str, str]] = [
    {
        "page": "Dashboard",
        "target_label": "Dashboard Workspace",
        "title": "Step 1 — Dashboard",
        "body": "This is your main workspace. Here you can see your document activity, recent conversations and workspace overview.",
        "example": "",
        "icon": "dashboard",
    },
    {
        "page": "Chat Workspace",
        "target_label": "Chat Interface",
        "title": "Step 2 — Chat Workspace",
        "body": "Ask questions about your uploaded documents. NexaDocs retrieves relevant content and generates answers with source references.",
        "example": "Example question: \"What are the main objectives mentioned in my document?\"",
        "icon": "chat",
    },
    {
        "page": "Documents",
        "target_label": "Document Upload Area",
        "title": "Step 3 — Documents",
        "body": "Upload your PDF and TXT files here. These documents are processed and prepared for intelligent search.",
        "example": "",
        "icon": "upload",
    },
    {
        "page": "Knowledge Base",
        "target_label": "Knowledge Base Explorer",
        "title": "Step 4 — Knowledge Base",
        "body": "Explore the processed document chunks, metadata and searchable information used by the retrieval system.",
        "example": "",
        "icon": "database",
    },
    {
        "page": "Evaluation",
        "target_label": "Evaluation Panel",
        "title": "Step 5 — Evaluation",
        "body": "Evaluate how well your system retrieves information and answers questions from your documents.",
        "example": "",
        "icon": "chart",
    },
    {
        "page": "Settings",
        "target_label": "Profile & Account Controls",
        "title": "Step 6 — Settings and Profile",
        "body": "Manage your profile, account preferences and application settings here.",
        "example": "",
        "icon": "settings",
    },
    {
        "page": "Dashboard",
        "target_label": "Ready to Explore",
        "title": "Step 7 — Finish",
        "body": "You're all set! Start uploading documents and exploring your knowledge.",
        "example": "",
        "icon": "check",
    },
]

# Crisp minimal geometric SVG icon set (no sparkle icons, no bucket icon)
_ICONS: dict[str, str] = {
    # NexaDocs linked-plane monogram logo
    "logo": (
        '<svg width="18" height="18" viewBox="0 0 24 24" fill="none">'
        '<rect x="3" y="4" width="7" height="16" rx="2" stroke="currentColor" stroke-width="2"/>'
        '<rect x="14" y="4" width="7" height="16" rx="2" stroke="currentColor" stroke-width="2"/>'
        '<path d="M9.5 7.5L14.5 16.5" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/>'
        '</svg>'
    ),
    "dashboard": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/></svg>',
    "chat": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>',
    "upload": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 14.899A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 2.5 8.242"/><path d="M12 12v9"/><path d="m16 16-4-4-4 4"/></svg>',
    "file": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/><line x1="16" y1="17" x2="8" y2="17"/></svg>',
    "layers": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><polygon points="12 2 2 7 12 12 22 7 12 2"/><polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/></svg>',
    "cpu": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="4" width="16" height="16" rx="2"/><rect x="9" y="9" width="6" height="6"/><line x1="9" y1="1" x2="9" y2="4"/><line x1="15" y1="1" x2="15" y2="4"/><line x1="9" y1="20" x2="9" y2="23"/><line x1="15" y1="20" x2="15" y2="23"/><line x1="20" y1="9" x2="23" y2="9"/><line x1="20" y1="14" x2="23" y2="14"/><line x1="1" y1="9" x2="4" y2="9"/><line x1="1" y1="14" x2="4" y2="14"/></svg>',
    "database": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/></svg>',
    "chart": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg>',
    "shield": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>',
    "settings": '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>',
    "alert": '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>',
    "search": '<svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>',
    "activity": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>',
    "check": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>',
    "user": '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>',
    "vault": (
        '<svg width="56" height="56" viewBox="0 0 64 64" fill="none">'
        '<polygon points="32,8 54,20 54,44 32,56 10,44 10,20" fill="currentColor" fill-opacity="0.08" stroke="#C6A15B" stroke-width="1.7" stroke-linejoin="round"/>'
        '<polygon points="32,16 46,24 46,40 32,48 18,40 18,24" fill="currentColor" fill-opacity="0.10" stroke="#A98543" stroke-width="1.2" stroke-linejoin="round"/>'
        '<polyline points="10,20 32,32 54,20" stroke="#C6A15B" stroke-width="1.4" stroke-opacity="0.7"/>'
        '<line x1="32" y1="32" x2="32" y2="56" stroke="#C6A15B" stroke-width="1.4" stroke-opacity="0.7"/>'
        '<circle cx="32" cy="32" r="4.2" fill="#C6A15B"/>'
        '</svg>'
    ),
    "compass": '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><polygon points="16.24 7.76 14.12 14.12 7.76 16.24 9.88 9.88 16.24 7.76"/></svg>',
    "lock": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>',
    "mail": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z"/><polyline points="22,6 12,13 2,6"/></svg>',
    "book": '<svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z"/></svg>',
}


def icon(name: str, color: str = "currentColor", size: int | None = None) -> str:
    svg = _ICONS.get(name, "")
    if not svg:
        return ""
    if size is not None:
        for base in ("15", "16", "17", "18", "20"):
            svg = svg.replace(f'width="{base}"', f'width="{size}"').replace(f'height="{base}"', f'height="{size}"')
    return f'<span style="display:inline-flex;align-items:center;justify-content:center;color:{color};flex-shrink:0;">{svg}</span>'


def esc(value: Any) -> str:
    return html.escape(str(value if value is not None else ""))


# ---------------------------------------------------------------------------
# Cached Shared Backend Resources (Performance + Multi-User Isolation)
# ---------------------------------------------------------------------------
@st.cache_resource(show_spinner=False)
def _get_sqlite_auth_service() -> AuthService:
    return AuthService()


def _get_session_access_token() -> str | None:
    bundle = st.session_state.get("supabase_session")
    if isinstance(bundle, dict) and bundle.get("access_token"):
        return str(bundle["access_token"])
    return None


def get_auth_service() -> AuthService | SupabaseAuthService:
    """Use per-run SupabaseAuthService when configured; never cache authenticated clients."""
    if is_supabase_configured():
        return SupabaseAuthService(token_provider=_get_session_access_token)
    return _get_sqlite_auth_service()


@st.cache_resource(show_spinner=False)
def get_shared_embedding_model():
    """Share one read-only EmbeddingModel across all users (zero duplicate RAM)."""
    from src.embeddings.embedding_model import EmbeddingModel

    return EmbeddingModel(settings.embedding_model_name)


@st.cache_resource(show_spinner=False)
def get_user_pipeline(user_id: str, top_k: int, min_score: float, chunk_size: int, chunk_overlap: int):
    """Build & cache a strictly isolated RAGPipeline (separate FAISS & registry) per user."""
    from src.rag.rag_pipeline import RAGPipeline

    user_cfg = build_user_config(
        user_id,
        settings,
        top_k=top_k,
        min_similarity_score=min_score,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
    return RAGPipeline(config=user_cfg, embedding_model=get_shared_embedding_model())


@st.cache_data(show_spinner=False)
def _cached_user_stats(user_id: str, _kb_version: int, _cfg_key: tuple[Any, ...]) -> dict[str, Any]:
    return get_user_pipeline(user_id, _cfg_key[2], _cfg_key[3], _cfg_key[0], _cfg_key[1]).get_dashboard_stats()


@st.cache_data(show_spinner=False)
def _cached_user_docs(user_id: str, _kb_version: int, _cfg_key: tuple[Any, ...]) -> list[dict[str, Any]]:
    return get_user_pipeline(user_id, _cfg_key[2], _cfg_key[3], _cfg_key[0], _cfg_key[1]).list_documents()


@st.cache_data(show_spinner=False)
def _cached_eval_report(user_id: str, path_str: str, mtime: float) -> dict[str, Any] | None:
    if not user_id or not path_str or mtime <= 0:
        return None
    try:
        with Path(path_str).open("r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


# ---------------------------------------------------------------------------
# Session & Routing Helpers
# ---------------------------------------------------------------------------
def _resolve_initial_theme() -> str:
    qp = st.query_params.get("theme", "")
    if isinstance(qp, list):
        qp = qp[0] if qp else ""
    return "light" if qp == "light" else "dark"


def init_session_state() -> None:
    defaults: dict[str, Any] = {
        "auth_token": None,
        "supabase_session": None,
        "public_page": "landing",  # landing | signin | signup | about | help | how_to_use | faq | privacy | terms | data_deletion | contact
        "landing_scroll_target": None,
        "theme": _resolve_initial_theme(),
        "lamp_last_seq": 0,
        "nav_page": "Dashboard",
        "pending_question": None,
        "messages": [],
        "messages_loaded_for": None,
        "kb_version": 0,
        "confirm_delete_doc_id": None,
        "confirm_upload_del_id": None,
        "confirm_cloud_del_id": None,
        "cloud_docs_cache": [],
        "cloud_docs_loaded_for": None,
        "cloud_docs_error": None,
        "cloud_download_payload": {},
        "removed_upload_ids": set(),
        "pg_stats_cache": None,
        "pg_stats_key": None,
        "pg_docs_cache": [],
        "pg_docs_key": None,
        "chat_filter_doc_ids": [],
        "eval_history": [],
        "ollama_status": None,
        "tour_active": False,
        "tour_step": 0,
        "tour_prompt_dismissed": False,
        "last_scrolled_tour_step": -1,
        "last_auth_notice": None,
        "auth_profile": None,
        "auth_verified_at": 0.0,
        "recovery_session": None,
        "recovery_error": None,
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


def _clear_private_user_state() -> None:
    for key in (
        "auth_token",
        "supabase_session",
        "messages",
        "messages_loaded_for",
        "pending_question",
        "confirm_delete_doc_id",
        "confirm_upload_del_id",
        "confirm_cloud_del_id",
        "cloud_docs_cache",
        "cloud_docs_loaded_for",
        "cloud_docs_error",
        "cloud_download_payload",
        "removed_upload_ids",
        "pg_stats_cache",
        "pg_stats_key",
        "pg_docs_cache",
        "pg_docs_key",
        "chat_filter_doc_ids",
        "eval_history",
        "ollama_status",
        "tour_active",
        "tour_step",
        "tour_prompt_dismissed",
        "last_scrolled_tour_step",
        "auth_profile",
        "auth_verified_at",
        "sup_submit_flash",
        "sup_form_nonce",
        "recovery_session",
        "recovery_error",
    ):
        if key in st.session_state:
            if key in ("messages", "eval_history", "cloud_docs_cache", "pg_docs_cache", "chat_filter_doc_ids"):
                st.session_state[key] = []
            elif key == "cloud_download_payload":
                st.session_state[key] = {}
            elif key == "removed_upload_ids":
                st.session_state[key] = set()
            elif key in ("tour_active", "tour_prompt_dismissed"):
                st.session_state[key] = False
            elif key in ("tour_step", "sup_form_nonce"):
                st.session_state[key] = 0
            elif key == "last_scrolled_tour_step":
                st.session_state[key] = -1
            elif key == "auth_verified_at":
                st.session_state[key] = 0.0
            else:
                st.session_state[key] = None
    st.session_state.nav_page = "Dashboard"
    st.session_state.kb_version = st.session_state.get("kb_version", 0) + 1
    if "s" in st.query_params:
        del st.query_params["s"]


def _invalidate_auth_profile_cache() -> None:
    st.session_state.auth_profile = None
    st.session_state.auth_verified_at = 0.0


def _get_current_user(auth: AuthService | SupabaseAuthService) -> UserProfile | None:
    # Security: never read auth tokens from URL query parameters (`?s=`).
    if "s" in st.query_params:
        del st.query_params["s"]

    if isinstance(auth, SupabaseAuthService):
        bundle = st.session_state.get("supabase_session")
        if not bundle:
            return None
        now = time.time()
        expires_at = float(bundle.get("expires_at") or 0)
        cached_prof = st.session_state.get("auth_profile")
        verified_at = float(st.session_state.get("auth_verified_at") or 0.0)
        # Fast path: reuse THIS session's verified profile for up to 60s (never global cache!)
        if (
            isinstance(cached_prof, UserProfile)
            and cached_prof.user_id == str(bundle.get("user_id") or "")
            and (not expires_at or (expires_at - now) > 60)
            and (now - verified_at) < 60.0
        ):
            st.session_state.auth_token = bundle["access_token"]
            return cached_prof

        user, active_bundle = auth.validate_session_bundle(bundle)
        if user is None or active_bundle is None:
            _clear_private_user_state()
            st.session_state.last_auth_notice = "Your session has expired. Please sign in again."
            return None
        st.session_state.supabase_session = active_bundle
        st.session_state.auth_token = active_bundle["access_token"]
        st.session_state.auth_profile = user
        st.session_state.auth_verified_at = now
        return user

    token = st.session_state.get("auth_token")
    if not token:
        return None
    user = auth.validate_session(token)
    if user is None:
        _clear_private_user_state()
        return None
    return user


def _sign_out(auth: AuthService | SupabaseAuthService) -> None:
    if isinstance(auth, SupabaseAuthService):
        auth.revoke_session(_get_session_access_token())
    else:
        auth.revoke_session(st.session_state.get("auth_token"))
    _clear_private_user_state()
    st.session_state.public_page = "landing"
    st.rerun()


def _navigate_to(page_key: str) -> None:
    st.session_state.nav_page = page_key


def _go_public(page_key: str) -> None:
    st.session_state.public_page = page_key


def _start_tour() -> None:
    st.session_state.tour_active = True
    st.session_state.tour_step = 0
    st.session_state.last_scrolled_tour_step = -1
    st.session_state.nav_page = _TOUR_STEPS[0]["page"]


def _new_chat(auth: AuthService, user_id: str) -> None:
    auth.clear_chat_history(user_id)
    st.session_state.messages = []
    st.session_state.nav_page = "Chat Workspace"


def _toggle_theme_once(new_seq: int, auth: AuthService, user: UserProfile | None) -> None:
    if new_seq > st.session_state.lamp_last_seq:
        st.session_state.lamp_last_seq = new_seq
        target = "light" if st.session_state.theme == "dark" else "dark"
        st.session_state.theme = target
        st.query_params["theme"] = target
        if user is not None:
            auth.set_theme_preference(user.user_id, target)
            _invalidate_auth_profile_cache()
        st.rerun()


def _invalidate_user_caches() -> None:
    st.session_state.kb_version = st.session_state.get("kb_version", 0) + 1
    st.session_state.pg_stats_cache = None
    st.session_state.pg_stats_key = None
    st.session_state.pg_docs_cache = []
    st.session_state.pg_docs_key = None
    _cached_user_stats.clear()
    _cached_user_docs.clear()


def _handle_recovery_redirect(auth: SupabaseAuthService) -> None:
    """Safely consume Supabase email confirmation & password recovery redirects without putting tokens in URLs."""
    qp = st.query_params
    qp_type = str(qp.get("type", "") or "").lower()
    has_code = "code" in qp
    has_token_hash = "token_hash" in qp and qp_type in ("recovery", "signup", "email")
    has_err = "error" in qp or "error_code" in qp
    if not (has_code or has_token_hash or has_err):
        return

    code = str(qp.get("code", "") or "") if has_code else ""
    token_hash = str(qp.get("token_hash", "") or "") if has_token_hash else ""
    err_code = str(qp.get("error_code", "") or qp.get("error", "") or "") if has_err else ""

    # Immediately strip redirect parameters from the browser URL bar.
    for key in ("code", "token_hash", "type", "error", "error_code", "error_description"):
        if key in qp:
            del qp[key]

    # Do not carry over any previous user session into verification or password recovery.
    _clear_private_user_state()

    # Handle signup/email confirmation links cleanly -> route to Sign In
    if qp_type in ("signup", "email"):
        st.session_state.public_page = "signin"
        if has_err:
            st.session_state.last_auth_notice = (
                "This confirmation link is invalid or has expired. If you already confirmed your email, please sign in."
            )
        elif has_token_hash:
            ok_c, msg_c = auth.verify_email_confirmation_token_hash(token_hash, otp_type=qp_type)
            st.session_state.last_auth_notice = msg_c
        else:
            st.session_state.last_auth_notice = "Your email address has been confirmed! Please sign in to continue."
        st.rerun()

    st.session_state.public_page = "reset_password"

    if has_err:
        if "expired" in err_code.lower() or "otp" in err_code.lower():
            st.session_state.recovery_error = "This password reset link has expired. Please request a new reset email from Sign In."
        else:
            st.session_state.recovery_error = "This password reset link is invalid or could not be verified. Please request a new reset email."
        st.rerun()

    if has_code:
        ok, msg, bundle = auth.exchange_recovery_code(code)
    else:
        ok, msg, bundle = auth.verify_recovery_token_hash(token_hash)

    if ok and bundle is not None:
        st.session_state.recovery_session = bundle
        st.session_state.recovery_error = None
    else:
        st.session_state.recovery_session = None
        st.session_state.recovery_error = msg
    st.rerun()


init_session_state()
auth = get_auth_service()
if isinstance(auth, SupabaseAuthService):
    _handle_recovery_redirect(auth)
cloud_store: SupabaseDocumentStore | None = (
    SupabaseDocumentStore(token_provider=_get_session_access_token)
    if isinstance(auth, SupabaseAuthService)
    else None
)
USE_PGVECTOR: bool = (cloud_store is not None) and (settings.vector_backend in ("auto", "pgvector"))
current_user = _get_current_user(auth)
IS_DARK = st.session_state.theme == "dark"


def _load_cloud_docs(force: bool = False) -> tuple[list[dict[str, Any]], str | None]:
    if cloud_store is None or current_user is None:
        return [], None
    # Fast path: reuse pg_docs_cache loaded for this session/version (avoids duplicate HTTPS query!)
    if not force and USE_PGVECTOR and st.session_state.get("pg_docs_key") is not None:
        pg_docs = st.session_state.get("pg_docs_cache") or []
        return [
            {
                "id": d.get("id") or d.get("doc_id"),
                "user_id": d.get("user_id"),
                "file_name": d.get("file_name") or d.get("filename"),
                "file_type": d.get("file_type"),
                "storage_path": d.get("storage_path"),
                "file_size_bytes": d.get("file_size_bytes", 0),
                "file_size_display": d.get("file_size_display", "—"),
                "status": d.get("raw_status") or ("ready" if d.get("status") == "Successfully indexed" else str(d.get("status", "uploaded")).lower()),
                "num_pages": d.get("num_pages", 0),
                "num_chunks": d.get("num_chunks", 0),
                "created_at": d.get("upload_date", ""),
                "updated_at": d.get("updated_at", ""),
            }
            for d in pg_docs
        ], None
    if force or st.session_state.cloud_docs_loaded_for != current_user.user_id:
        ok, err, docs = cloud_store.list_documents(current_user.user_id)
        st.session_state.cloud_docs_loaded_for = current_user.user_id
        st.session_state.cloud_docs_cache = docs if ok else []
        st.session_state.cloud_docs_error = None if ok else err
    return st.session_state.cloud_docs_cache, st.session_state.cloud_docs_error


def _refresh_cloud_docs() -> None:
    st.session_state.cloud_docs_loaded_for = None
    st.session_state.cloud_download_payload = {}


# ---------------------------------------------------------------------------
# Strict Luxury Gold / White / Light Grey / Black CSS Design System
# ---------------------------------------------------------------------------
@st.cache_data(show_spinner=False)
def build_luxury_css(is_dark: bool, authenticated: bool, tour_active: bool) -> str:
    if is_dark:
        palette = """
            --gold: #C6A15B;
            --gold-rich: #A98543;
            --gold-tint: rgba(198, 161, 91, 0.14);
            --gold-border: rgba(198, 161, 91, 0.42);
            --gold-shadow: 0 4px 16px -6px rgba(198, 161, 91, 0.42);
            --bg-main: #101010;
            --bg-sidebar: #141414;
            --bg-card: #191919;
            --bg-card-hover: #212121;
            --bg-secondary: #202020;
            --bg-input: #242424;
            --bg-table-head: #151515;
            --text-primary: #FAFAF8;
            --text-secondary: #B8B6B0;
            --text-muted: #8E8C86;
            --border-subtle: rgba(232, 231, 227, 0.12);
            --border-strong: rgba(232, 231, 227, 0.22);
            --focus-ring: rgba(198, 161, 91, 0.32);
            --shadow-card: 0 6px 22px -12px rgba(0, 0, 0, 0.72);
            --row-hover: rgba(198, 161, 91, 0.06);
            --active-bg: rgba(198, 161, 91, 0.13);
            --active-bd: rgba(198, 161, 91, 0.46);
            --active-fg: #C6A15B;
            --btn-primary-fg: #101010;
            --badge-ready-bg: rgba(198, 161, 91, 0.16);
            --badge-ready-fg: #C6A15B;
            --badge-ready-bd: rgba(198, 161, 91, 0.42);
            --badge-neutral-bg: #242424;
            --badge-neutral-fg: #E8E7E3;
            --badge-neutral-bd: rgba(232, 231, 227, 0.18);
            --badge-muted-bg: #1F1F1F;
            --badge-muted-fg: #B8B6B0;
            --badge-muted-bd: rgba(184, 182, 176, 0.26);
            --alert-bg: #1D1B17;
            --alert-bd: rgba(198, 161, 91, 0.40);
            --glass-surface: rgba(25, 25, 25, 0.78);
            --scroll-track: #141414;
            --scroll-thumb: #3D3B37;
            --scroll-thumb-hover: #C6A15B;
        """
    else:
        palette = """
            --gold: #C6A15B;
            --gold-rich: #A98543;
            --gold-tint: rgba(198, 161, 91, 0.12);
            --gold-border: rgba(169, 133, 67, 0.46);
            --gold-shadow: 0 4px 14px -6px rgba(169, 133, 67, 0.45);
            --bg-main: #FAFAF8;
            --bg-sidebar: #FFFFFF;
            --bg-card: #FFFFFF;
            --bg-card-hover: #F5F4F1;
            --bg-secondary: #F2F1EE;
            --bg-input: #FFFFFF;
            --bg-table-head: #F2F1EE;
            --text-primary: #191919;
            --text-secondary: #686661;
            --text-muted: #84827C;
            --border-subtle: #E8E7E3;
            --border-strong: #D4D2CC;
            --focus-ring: rgba(198, 161, 91, 0.28);
            --shadow-card: 0 2px 14px -6px rgba(25, 25, 25, 0.10);
            --row-hover: rgba(198, 161, 91, 0.06);
            --active-bg: rgba(198, 161, 91, 0.12);
            --active-bd: rgba(169, 133, 67, 0.48);
            --active-fg: #8C6D33;
            --btn-primary-fg: #191919;
            --badge-ready-bg: rgba(198, 161, 91, 0.14);
            --badge-ready-fg: #7D602B;
            --badge-ready-bd: rgba(169, 133, 67, 0.46);
            --badge-neutral-bg: #F2F1EE;
            --badge-neutral-fg: #191919;
            --badge-neutral-bd: #DCDAD4;
            --badge-muted-bg: #F6F5F2;
            --badge-muted-fg: #686661;
            --badge-muted-bd: #E8E7E3;
            --alert-bg: #F7F3EA;
            --alert-bd: rgba(169, 133, 67, 0.42);
            --glass-surface: rgba(255, 255, 255, 0.84);
            --scroll-track: #F2F1EE;
            --scroll-thumb: #C9C7C1;
            --scroll-thumb-hover: #A98543;
        """

    sb_hide_css = (
        """
        [data-testid="stSidebar"], [data-testid="stSidebarCollapseButton"],
        [data-testid="collapsedControl"], [data-testid="stExpandSidebarButton"] {
            display: none !important;
        }
        """
        if not authenticated
        else """
        @media (min-width: 769px) {
            [data-testid="stSidebarCollapseButton"],
            [data-testid="collapsedControl"],
            [data-testid="stExpandSidebarButton"],
            section[data-testid="stSidebar"] button[kind="headerNoPadding"] {
                display: none !important;
            }
            section[data-testid="stSidebar"] {
                transform: none !important;
                visibility: visible !important;
                width: 262px !important;
                min-width: 262px !important;
                max-width: 262px !important;
            }
        }
        """
    )

    tour_sb_css = (
        """
        section[data-testid="stSidebar"] .stButton > button[kind="primary"],
        section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] {
            box-shadow: inset 3px 0 0 #C6A15B, 0 0 0 2px rgba(198, 161, 91, 0.72), 0 0 20px rgba(198, 161, 91, 0.34) !important;
            animation: spotlightPulse 2s ease-in-out infinite !important;
        }
        .stMainBlockContainer, section.main .block-container {
            padding-bottom: 10.5rem !important;
        }
        """
        if tour_active
        else ""
    )

    return f"""
<style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&family=JetBrains+Mono:wght@400;500;600&display=swap');

    :root {{ {palette} --radius-sm: 10px; --radius-md: 12px; --radius-lg: 16px; --btn-h: 40px; --ctrl-h: 42px; }}

    @keyframes waveBar {{
        0%, 100% {{ transform: scaleY(0.35); opacity: 0.55; }}
        50% {{ transform: scaleY(1.0); opacity: 1; }}
    }}
    @keyframes floatSlow {{
        0%, 100% {{ transform: translateY(0px) rotateX(10deg) rotateY(-12deg); }}
        50% {{ transform: translateY(-9px) rotateX(12deg) rotateY(-9deg); }}
    }}
    @keyframes floatCardA {{
        0%, 100% {{ transform: translate3d(0, 0, 32px) rotateZ(-4deg); }}
        50% {{ transform: translate3d(6px, -10px, 44px) rotateZ(-2deg); }}
    }}
    @keyframes floatCardB {{
        0%, 100% {{ transform: translate3d(0, 0, 48px) rotateZ(5deg); }}
        50% {{ transform: translate3d(-6px, -8px, 60px) rotateZ(3deg); }}
    }}
    @keyframes vaultPulse {{
        0%, 100% {{ transform: rotateX(14deg) rotateY(-14deg) scale(1); filter: drop-shadow(0 8px 18px rgba(198,161,91,0.18)); }}
        50% {{ transform: rotateX(16deg) rotateY(-10deg) scale(1.04); filter: drop-shadow(0 12px 26px rgba(198,161,91,0.34)); }}
    }}
    @keyframes vaultCardGlide {{
        0% {{ opacity: 0; transform: translateX(-34px) translateY(-10px) scale(0.92); }}
        45% {{ opacity: 1; transform: translateX(0) translateY(0) scale(1); }}
        85% {{ opacity: 0.9; transform: translateX(26px) scale(0.94); }}
        100% {{ opacity: 0.35; transform: translateX(52px) scale(0.76); }}
    }}
    @keyframes trailDash {{
        0% {{ background-position: 0% 50%; }}
        100% {{ background-position: 200% 50%; }}
    }}
    @keyframes spotlightPulse {{
        0%, 100% {{ box-shadow: 0 0 0 2px rgba(198,161,91,0.68), 0 0 18px rgba(198,161,91,0.22); }}
        50% {{ box-shadow: 0 0 0 3px rgba(198,161,91,0.92), 0 0 28px rgba(198,161,91,0.40); }}
    }}

    html, body, [class*="css"], .stApp {{
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif !important;
        color: var(--text-primary) !important;
        scroll-behavior: smooth;
    }}
    code, pre, .mono {{ font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, monospace !important; }}
    .stApp {{ background-color: var(--bg-main) !important; transition: background-color 0.25s ease; }}

    #MainMenu, footer, [data-testid="stDeployButton"], [data-testid="stDecoration"], [data-testid="stToolbar"], [data-testid="stHeaderActionElements"] {{
        display: none !important;
    }}
    header[data-testid="stHeader"] {{ background: transparent !important; }}
    {sb_hide_css}

    .block-container {{
        padding-top: 0.75rem !important;
        padding-bottom: 2.2rem !important;
        padding-left: 1.65rem !important;
        padding-right: 1.65rem !important;
        max-width: 1280px !important;
    }}

    * {{ scrollbar-width: thin; scrollbar-color: var(--scroll-thumb) var(--scroll-track); }}
    *::-webkit-scrollbar {{ width: 7px; height: 7px; }}
    *::-webkit-scrollbar-track {{ background: var(--scroll-track); border-radius: 999px; }}
    *::-webkit-scrollbar-thumb {{ background: var(--scroll-thumb); border-radius: 999px; }}
    *::-webkit-scrollbar-thumb:hover {{ background: var(--scroll-thumb-hover); }}

    /* Sidebar (Fixed Left — No Collapse Button) */
    section[data-testid="stSidebar"] {{
        background: var(--bg-sidebar) !important;
        border-right: 1px solid var(--border-subtle) !important;
    }}
    section[data-testid="stSidebar"] hr {{ border-color: var(--border-subtle) !important; margin: 0.85rem 0 !important; }}
    .sb-brand {{ display: flex; align-items: center; gap: 0.72rem; padding: 0.3rem 0.15rem 1.0rem 0.15rem; }}
    .brand-mark {{
        width: 38px; height: 38px; border-radius: 10px;
        background: linear-gradient(145deg, #C6A15B 0%, #A98543 100%);
        color: #101010; display: flex; align-items: center; justify-content: center; flex-shrink: 0;
        box-shadow: var(--gold-shadow);
    }}
    .brand-title {{ font-size: 1.02rem; font-weight: 800; letter-spacing: 0.04em; color: var(--text-primary); line-height: 1.1; }}
    .brand-sub {{ font-size: 0.69rem; color: var(--text-muted); margin-top: 0.14rem; }}
    .sb-section-label, .section-label {{
        font-size: 0.67rem; font-weight: 700; text-transform: uppercase;
        letter-spacing: 0.10em; color: var(--text-muted); margin: 0.5rem 0 0.42rem 0.15rem;
    }}
    section[data-testid="stSidebar"] .stButton > button,
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"] {{
        justify-content: flex-start !important; border-radius: var(--radius-sm) !important;
        font-size: 0.86rem !important; font-weight: 500 !important; padding: 0.52rem 0.86rem !important;
        min-height: 42px !important; border: 1px solid transparent !important;
        background: transparent !important; color: var(--text-secondary) !important; box-shadow: none !important;
    }}
    section[data-testid="stSidebar"] .stButton > button:hover,
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-secondary"]:hover {{
        background: var(--row-hover) !important; color: var(--text-primary) !important; border-color: var(--border-subtle) !important;
    }}
    section[data-testid="stSidebar"] .stButton > button[kind="primary"],
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] {{
        background: var(--active-bg) !important; border: 1px solid var(--active-bd) !important;
        color: var(--active-fg) !important; font-weight: 600 !important;
        box-shadow: inset 3px 0 0 var(--gold) !important;
    }}
    section[data-testid="stSidebar"] .stButton > button[kind="primary"] *,
    section[data-testid="stSidebar"] button[data-testid="stBaseButton-primary"] * {{ color: var(--active-fg) !important; }}
    {tour_sb_css}

    /* Topbar & Circular Profile Avatar */
    .topbar {{
        display: flex; align-items: center; justify-content: space-between; gap: 0.9rem;
        min-height: 60px; padding: 0.68rem 1.05rem; border-radius: var(--radius-md);
        background: var(--bg-card); border: 1px solid var(--border-subtle); box-shadow: var(--shadow-card);
    }}
    .topbar-title {{ font-size: 0.96rem; font-weight: 700; color: var(--text-primary); }}
    .topbar-sub {{ font-size: 0.73rem; color: var(--text-muted); margin-top: 0.08rem; }}
    .topbar-right {{ display: flex; align-items: center; gap: 0.45rem; flex-wrap: wrap; }}

    div[data-testid="stColumn"]:has(.avatar-anchor) [data-testid="stPopover"] {{
        display: flex !important; justify-content: center !important;
    }}
    div[data-testid="stColumn"]:has(.avatar-anchor) button[data-testid="stPopoverButton"],
    [data-testid="stPopover"] button[data-testid="stPopoverButton"] {{
        width: 42px !important; min-width: 42px !important; max-width: 42px !important;
        height: 42px !important; min-height: 42px !important; max-height: 42px !important;
        border-radius: 999px !important; padding: 0 !important;
        background: linear-gradient(145deg, #C6A15B 0%, #A98543 100%) !important;
        border: 2px solid var(--gold-border) !important; color: #101010 !important;
        font-weight: 800 !important; font-size: 0.86rem !important; box-shadow: var(--gold-shadow) !important;
        display: inline-flex !important; align-items: center !important; justify-content: center !important;
    }}
    [data-testid="stPopover"] button[data-testid="stPopoverButton"]:hover {{ filter: brightness(1.06) !important; }}
    [data-testid="stPopover"] button[data-testid="stPopoverButton"] svg,
    [data-testid="stPopover"] button[data-testid="stPopoverButton"] [data-testid="stIconMaterial"],
    [data-testid="stPopover"] button[data-testid="stPopoverButton"] span:has([data-testid="stIconMaterial"]) {{
        display: none !important;
    }}
    [data-testid="stPopover"] button[data-testid="stPopoverButton"] > div,
    [data-testid="stPopover"] button[data-testid="stPopoverButton"] [data-testid="stMarkdownContainer"] {{
        display: flex !important; justify-content: center !important; align-items: center !important;
        width: 100% !important; height: 100% !important; padding: 0 !important; margin: 0 !important; gap: 0 !important;
    }}
    [data-testid="stPopover"] button[data-testid="stPopoverButton"] p,
    [data-testid="stPopover"] button[data-testid="stPopoverButton"] span,
    [data-testid="stPopover"] button[data-testid="stPopoverButton"] div {{
        color: #101010 !important; font-weight: 800 !important; font-size: 0.86rem !important;
        margin: 0 !important; line-height: 1 !important; text-align: center !important;
    }}
    div[data-testid="stElementContainer"]:has(.avatar-anchor) {{ display: none !important; }}
    iframe[title*="docurag_pull_lamp"] {{ background: transparent !important; border: none !important; display: block !important; margin-left: auto !important; }}

    [data-testid="stPopoverBody"], [data-baseweb="popover"] {{
        background: var(--bg-card) !important; border: 1px solid var(--border-strong) !important;
        border-radius: var(--radius-md) !important; color: var(--text-primary) !important;
    }}

    /* Dialogs */
    div[role="dialog"], [data-testid="stDialog"] [role="dialog"], [data-testid="stDialog"] > div > div {{
        background: var(--bg-card) !important; border: 1px solid var(--gold-border) !important;
        border-radius: var(--radius-lg) !important; color: var(--text-primary) !important;
        box-shadow: var(--shadow-card) !important;
    }}
    div[role="dialog"] p, div[role="dialog"] li, div[role="dialog"] span, div[role="dialog"] strong,
    div[role="dialog"] h1, div[role="dialog"] h2, div[role="dialog"] h3, div[role="dialog"] label {{ color: var(--text-primary) !important; }}
    div[role="dialog"] hr {{ border-color: var(--border-subtle) !important; }}
    div[role="dialog"] button[aria-label="Close"] {{ background: transparent !important; border: none !important; color: var(--text-secondary) !important; }}
    div[role="dialog"] button[aria-label="Close"] svg, div[role="dialog"] button[aria-label="Close"] span {{ fill: currentColor !important; color: var(--text-secondary) !important; }}
    div[role="dialog"] button[aria-label="Close"]:hover, div[role="dialog"] button[aria-label="Close"]:hover svg {{ color: var(--gold) !important; }}

    /* Public Landing Navigation Links */
    .pub-nav-links {{ display: flex; align-items: center; gap: 1.4rem; }}
    .pub-nav-link {{
        font-size: 0.88rem; font-weight: 500; color: var(--text-secondary) !important;
        text-decoration: none !important; transition: color 0.16s ease;
    }}
    .pub-nav-link:hover {{ color: var(--gold) !important; }}
    .nexa-anchor-btn {{
        display: inline-flex; align-items: center; justify-content: center; gap: 0.45rem;
        min-height: 40px; padding: 0.48rem 1.05rem; border-radius: var(--radius-sm);
        border: 1px solid var(--border-strong); background: var(--bg-card);
        color: var(--text-primary) !important; font-size: 0.86rem; font-weight: 500;
        text-decoration: none !important; transition: border-color 0.15s ease, background 0.15s ease;
    }}
    .nexa-anchor-btn:hover {{ border-color: var(--gold); background: var(--bg-card-hover); color: var(--gold) !important; }}

    /* 3D Hero & Auth Visual Stage (Lightweight Pure CSS 3D) */
    .scene-3d {{
        position: relative; width: 100%; min-height: 360px; perspective: 1000px;
        display: flex; align-items: center; justify-content: center; padding: 1.4rem 0.6rem;
        overflow: hidden; border-radius: var(--radius-lg);
        background: radial-gradient(circle at 55% 45%, var(--gold-tint) 0%, transparent 66%);
    }}
    .scene-3d.compact {{ min-height: 320px; }}
    .glass-core {{
        position: relative; width: 290px; height: 220px; transform-style: preserve-3d;
        border-radius: 18px; background: var(--glass-surface);
        backdrop-filter: blur(12px); -webkit-backdrop-filter: blur(12px);
        border: 1px solid var(--gold-border);
        box-shadow: 0 28px 60px -24px rgba(0, 0, 0, 0.55), inset 0 1px 0 rgba(255, 255, 255, 0.14);
        padding: 1.15rem 1.2rem; animation: floatSlow 7s ease-in-out infinite;
    }}
    .glass-core-head {{ display: flex; align-items: center; justify-content: space-between; margin-bottom: 0.7rem; }}
    .glass-dot-row {{ display: flex; gap: 5px; }}
    .glass-dot {{ width: 7px; height: 7px; border-radius: 999px; background: var(--gold); opacity: 0.7; }}
    .glass-line {{ height: 7px; border-radius: 999px; background: var(--border-strong); margin-bottom: 0.5rem; }}
    .glass-line.gold {{ background: linear-gradient(90deg, #C6A15B, #A98543); opacity: 0.85; }}
    .glass-line.short {{ width: 58%; }}
    .glass-line.med {{ width: 78%; }}
    .float-doc {{
        position: absolute; width: 112px; padding: 0.65rem 0.72rem; border-radius: 12px;
        background: var(--bg-card); border: 1px solid var(--gold-border);
        box-shadow: 0 18px 34px -14px rgba(0, 0, 0, 0.5);
        font-size: 0.68rem; font-weight: 700; color: var(--text-primary);
    }}
    .float-doc .fd-bar {{ height: 4px; border-radius: 999px; background: var(--border-strong); margin-top: 0.35rem; }}
    .float-doc .fd-bar.g {{ background: var(--gold); width: 72%; }}
    .float-doc.left {{ left: 4%; top: 14%; animation: floatCardA 6s ease-in-out infinite; }}
    .float-doc.right {{ right: 4%; bottom: 14%; animation: floatCardB 6.6s ease-in-out infinite; }}
    .float-doc.top-r {{ right: 8%; top: 10%; width: 96px; animation: floatCardA 5.8s ease-in-out infinite reverse; }}
    .gold-orbit {{
        position: absolute; width: 320px; height: 320px; border-radius: 999px;
        border: 1px dashed var(--gold-border); opacity: 0.55; pointer-events: none;
        transform: rotateX(68deg);
    }}

    /* Landing Sections */
    .lp-title {{ font-size: 2.65rem; font-weight: 800; letter-spacing: -0.03em; line-height: 1.1; color: var(--text-primary); margin: 0 0 0.75rem 0; }}
    .lp-tag {{ font-size: 1.05rem; font-weight: 600; color: var(--gold); margin: 0 0 0.8rem 0; }}
    .lp-desc {{ font-size: 0.96rem; color: var(--text-secondary); line-height: 1.62; max-width: 560px; margin: 0 0 1.45rem 0; }}
    .lp-section-head {{ text-align: center; max-width: 660px; margin: 2.6rem auto 1.4rem auto; }}
    .lp-section-kicker {{ font-size: 0.72rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.12em; color: var(--gold); margin-bottom: 0.38rem; }}
    .lp-section-title {{ font-size: 1.65rem; font-weight: 800; letter-spacing: -0.02em; color: var(--text-primary); margin: 0 0 0.4rem 0; }}
    .lp-section-sub {{ font-size: 0.92rem; color: var(--text-secondary); margin: 0; line-height: 1.55; }}
    .feat-grid {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 0.95rem; margin-bottom: 0.6rem; }}
    .step-grid {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 0.9rem; margin-bottom: 0.8rem; }}
    @media (max-width: 980px) {{ .feat-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} .step-grid {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
    @media (max-width: 640px) {{ .feat-grid, .step-grid {{ grid-template-columns: 1fr; }} .lp-title {{ font-size: 1.95rem; }} .pub-nav-links {{ display: none; }} }}
    .feat-card, .step-card {{
        background: var(--bg-card); border: 1px solid var(--border-subtle); border-radius: var(--radius-md);
        padding: 1.15rem 1.2rem; box-shadow: var(--shadow-card); transition: transform 0.16s ease, border-color 0.16s ease;
    }}
    .feat-card:hover, .step-card:hover {{ transform: translateY(-2px); border-color: var(--gold-border); }}
    .step-num {{ font-size: 0.72rem; font-weight: 800; color: var(--gold); letter-spacing: 0.08em; margin-bottom: 0.35rem; font-family: 'JetBrains Mono', monospace; }}
    .feat-title {{ font-size: 0.94rem; font-weight: 700; color: var(--text-primary); margin: 0.45rem 0 0.25rem 0; }}
    .feat-desc {{ font-size: 0.83rem; color: var(--text-secondary); line-height: 1.5; margin: 0; }}

    /* Tour Spotlight & Sticky Bottom Action Bar */
    .tour-sticky-marker {{ display: none !important; }}
    div[data-testid="stVerticalBlockBorderWrapper"]:has(.tour-sticky-marker),
    div[data-testid="stLayoutWrapper"]:has(.tour-sticky-marker),
    div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .tour-sticky-marker) {{
        position: sticky !important;
        bottom: 0.75rem !important;
        z-index: 950 !important;
        background: var(--bg-card) !important;
        backdrop-filter: blur(14px) !important;
        -webkit-backdrop-filter: blur(14px) !important;
        border: 1px solid var(--gold) !important;
        border-radius: var(--radius-md) !important;
        padding: 0.85rem 1.1rem 0.75rem 1.1rem !important;
        margin: 1rem 0 0.35rem 0 !important;
        box-shadow: 0 12px 32px rgba(0, 0, 0, 0.35), 0 0 0 2px var(--focus-ring) !important;
    }}
    .tour-banner {{
        background: transparent;
        border: none;
        padding: 0 0 0.55rem 0;
        margin: 0;
    }}
    .tour-progress-track {{ width: 100%; height: 4px; border-radius: 999px; background: var(--border-subtle); overflow: hidden; margin-top: 0.55rem; }}
    .tour-progress-fill {{ height: 100%; background: linear-gradient(90deg, #A98543, #C6A15B); border-radius: 999px; }}
    .tour-marker {{ display: none !important; }}
    [data-testid="stVerticalBlockBorderWrapper"]:has(.tour-marker),
    [data-testid="stVerticalBlock"]:has(> [data-testid="stElementContainer"] .tour-marker) {{
        border: 2px solid var(--gold) !important; border-radius: var(--radius-lg) !important;
        padding: 0.75rem 0.95rem !important; margin: 0.2rem 0 0.75rem 0 !important;
        animation: spotlightPulse 2.1s ease-in-out infinite !important;
        background: var(--gold-tint) !important;
        scroll-margin-top: 84px !important;
    }}
    .tour-pill {{
        display: inline-flex; align-items: center; gap: 0.35rem; font-size: 0.7rem; font-weight: 700;
        text-transform: uppercase; letter-spacing: 0.08em; color: var(--gold); margin-bottom: 0.25rem;
    }}
    @media (max-width: 768px) {{
        div[data-testid="stVerticalBlockBorderWrapper"]:has(.tour-sticky-marker),
        div[data-testid="stVerticalBlock"]:has(> div[data-testid="stElementContainer"] .tour-sticky-marker) {{
            bottom: 0.4rem !important;
            padding: 0.7rem 0.75rem 0.6rem 0.75rem !important;
        }}
        .tour-banner p {{ font-size: 0.81rem !important; }}
    }}

    /* Premium Gold Waveform Loader */
    .gold-loader {{
        display: flex; align-items: center; gap: 0.75rem;
        padding: 0.72rem 1rem; border-radius: var(--radius-md);
        background: var(--bg-card); border: 1px solid var(--gold-border); margin: 0.45rem 0;
    }}
    .wave-bars {{ display: inline-flex; align-items: center; gap: 3px; height: 18px; }}
    .wave-bars span {{
        width: 3px; height: 100%; border-radius: 999px;
        background: linear-gradient(180deg, #C6A15B, #A98543); animation: waveBar 0.95s ease-in-out infinite;
    }}
    .wave-bars span:nth-child(2) {{ animation-delay: 0.12s; }}
    .wave-bars span:nth-child(3) {{ animation-delay: 0.24s; }}
    .wave-bars span:nth-child(4) {{ animation-delay: 0.36s; }}
    .wave-bars span:nth-child(5) {{ animation-delay: 0.48s; }}
    .gold-loader-txt {{ font-size: 0.84rem; font-weight: 500; color: var(--text-primary); }}

    /* Digital Document Vault Transfer Stage (ZERO bucket icon, ZERO overlap above dropzone) */
    .vault-stage {{
        display: grid; grid-template-columns: 1.35fr 0.6fr 0.85fr; align-items: center; gap: 0.85rem;
        background: var(--bg-card); border: 1px solid var(--gold-border); border-radius: var(--radius-lg);
        padding: 1.2rem 1.35rem; margin-top: 0.85rem; box-shadow: var(--shadow-card);
    }}
    @media (max-width: 780px) {{ .vault-stage {{ grid-template-columns: 1fr; text-align: center; }} }}
    .vault-queue {{ display: flex; flex-direction: column; gap: 0.45rem; }}
    .vault-file-card {{
        display: flex; align-items: center; justify-content: space-between; gap: 0.6rem;
        padding: 0.56rem 0.82rem; border-radius: 10px; background: var(--bg-secondary);
        border: 1px solid var(--gold-border); font-size: 0.8rem; color: var(--text-primary);
    }}
    .vault-file-card.transferring {{ animation: vaultCardGlide 1.45s cubic-bezier(0.22, 1, 0.36, 1) infinite; }}
    .vault-trail {{
        height: 2px; width: 100%; border-radius: 999px;
        background: repeating-linear-gradient(90deg, rgba(198,161,91,0.18) 0 10px, #C6A15B 10px 24px);
        background-size: 200% 100%;
    }}
    .vault-trail.active {{ animation: trailDash 1.1s linear infinite; }}
    .vault-hub {{
        display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 0.35rem;
        padding: 0.9rem; border-radius: 14px; perspective: 600px;
        background: radial-gradient(circle, var(--gold-tint) 0%, transparent 72%);
        border: 1px solid var(--border-subtle);
    }}
    .vault-hub-icon {{ color: var(--gold); transform: rotateX(12deg) rotateY(-12deg); }}
    .vault-hub-icon.active {{ animation: vaultPulse 1.4s ease-in-out infinite; }}
    .vault-hub-title {{ font-size: 0.84rem; font-weight: 700; color: var(--text-primary); }}
    .vault-hub-sub {{ font-size: 0.72rem; color: var(--text-secondary); }}

    /* Unobstructed Native Streamlit Dropzone — Full Primary Upload Target */
    [data-testid="stFileUploader"] {{ margin-top: 0 !important; }}
    [data-testid="stFileUploader"] > label {{ display: none !important; }}
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"] {{
        background: var(--bg-card) !important;
        border: 2px dashed var(--gold-border) !important;
        border-radius: var(--radius-lg) !important;
        min-height: 235px !important;
        padding: 2.15rem 1.75rem !important;
        display: flex !important; flex-direction: column !important;
        align-items: center !important; justify-content: center !important; gap: 0.72rem !important;
        cursor: pointer !important; text-align: center !important;
        position: relative !important;
        transition: border-color 0.18s ease, box-shadow 0.18s ease, background 0.18s ease !important;
    }}
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"]::before {{
        content: "+" !important;
        order: 1 !important;
        width: 56px !important;
        height: 56px !important;
        border-radius: 999px !important;
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
        background: var(--gold-tint) !important;
        border: 1.5px solid var(--gold) !important;
        color: var(--gold) !important;
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important;
        font-size: 32px !important;
        font-weight: 300 !important;
        line-height: 1 !important;
        padding-bottom: 2px !important;
        box-shadow: 0 4px 16px rgba(198, 161, 91, 0.16) !important;
        pointer-events: none !important;
        transition: transform 0.18s ease, background 0.18s ease, box-shadow 0.18s ease !important;
    }}
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"]:hover,
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"]:focus-within {{
        border-color: var(--gold) !important;
        background: var(--bg-card-hover) !important;
        box-shadow: 0 0 0 4px var(--focus-ring) !important;
    }}
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"]:hover::before,
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"]:focus-within::before {{
        transform: scale(1.06) !important;
        background: rgba(198, 161, 91, 0.22) !important;
        box-shadow: 0 6px 20px rgba(198, 161, 91, 0.26) !important;
    }}
    [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzoneInstructions"] {{
        order: 2 !important;
        display: flex !important;
        flex-direction: column !important;
        align-items: center !important;
        gap: 0.22rem !important;
        margin: 0 !important;
        pointer-events: none !important;
    }}
    [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzoneInstructions"]::before {{
        content: "Drag & drop your files here" !important;
        display: block !important;
        font-size: 1rem !important;
        font-weight: 700 !important;
        letter-spacing: -0.01em !important;
        color: var(--text-primary) !important;
    }}
    [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzoneInstructions"] span,
    [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzoneInstructions"] small,
    [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzoneInstructions"] div {{
        color: var(--text-secondary) !important;
        font-size: 0.8rem !important;
        margin: 0 !important;
    }}
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"] > span {{
        order: 3 !important;
        margin-top: 0.2rem !important;
    }}
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"]:has([data-testid="stFileChips"]) {{
        flex-direction: row !important;
        flex-wrap: wrap !important;
        align-items: center !important;
        justify-content: center !important;
        min-height: 96px !important;
        padding: 1rem 1.2rem !important;
        gap: 0.7rem !important;
    }}
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"]:has([data-testid="stFileChips"])::before {{
        display: none !important;
    }}
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"]:has([data-testid="stFileChips"]) [data-testid="stFileUploaderDropzoneInstructions"]::before {{
        display: none !important;
    }}
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"]:has([data-testid="stFileChips"]) [data-testid="stBaseButton-borderlessIcon"] {{
        background: var(--gold-tint) !important;
        background-image: none !important;
        border: 1.5px solid var(--gold) !important;
        border-radius: 999px !important;
        min-width: 40px !important;
        min-height: 40px !important;
        width: 40px !important;
        height: 40px !important;
        padding: 0 !important;
        display: inline-flex !important;
        align-items: center !important;
        justify-content: center !important;
        color: var(--gold) !important;
        box-shadow: 0 2px 10px rgba(198, 161, 91, 0.18) !important;
        transition: transform 0.14s ease, background 0.14s ease !important;
    }}
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"]:has([data-testid="stFileChips"]) [data-testid="stBaseButton-borderlessIcon"] *,
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"]:has([data-testid="stFileChips"]) [data-testid="stBaseButton-borderlessIcon"] [data-testid="stIconMaterial"] {{
        color: var(--gold) !important;
        font-family: 'Material Symbols Rounded' !important;
        font-size: 20px !important;
    }}
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"]:has([data-testid="stFileChips"]) [data-testid="stBaseButton-borderlessIcon"]:hover {{
        background: rgba(198, 161, 91, 0.24) !important;
        transform: scale(1.06) !important;
    }}
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"]:has([data-testid="stFileChips"]) > div {{
        display: flex !important;
        flex-wrap: wrap !important;
        align-items: center !important;
        justify-content: center !important;
        gap: 0.7rem !important;
    }}
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"] > span > button {{
        background-color: #C6A15B !important;
        background-image: linear-gradient(145deg, #C6A15B 0%, #A98543 100%) !important;
        color: #101010 !important;
        border: 1px solid #A98543 !important;
        font-weight: 600 !important;
        font-size: 0.86rem !important;
        border-radius: var(--radius-sm) !important;
        min-height: 42px !important;
        padding: 0.5rem 1.4rem !important;
        box-shadow: var(--gold-shadow) !important;
        transition: transform 0.14s ease, filter 0.14s ease !important;
    }}
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"] > span > button:hover {{
        filter: brightness(1.06) !important;
        transform: translateY(-1px) !important;
    }}
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"] > span > button *,
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"] > span > button span,
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"] > span > button p {{
        color: #101010 !important;
    }}
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"] > span > button [data-testid="stIconMaterial"] {{
        color: #101010 !important;
        font-family: 'Material Symbols Rounded' !important;
        font-size: 18px !important;
    }}
    [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"] > span > button svg {{
        color: #101010 !important;
        stroke: #101010 !important;
        fill: none !important;
    }}
    [data-testid="stFileUploader"] [data-testid="stFileChipDeleteBtn"] button,
    [data-testid="stFileUploader"] [data-testid="stFileChips"] button {{
        background: transparent !important;
        background-image: none !important;
        border: none !important;
        box-shadow: none !important;
        width: auto !important;
        height: auto !important;
        min-height: 28px !important;
        min-width: 28px !important;
        padding: 0.2rem !important;
        color: var(--text-secondary) !important;
    }}
    [data-testid="stFileUploader"] [data-testid="stFileChipDeleteBtn"] button:hover,
    [data-testid="stFileUploader"] [data-testid="stFileChips"] button:hover {{
        color: var(--gold) !important;
        background: transparent !important;
    }}
    [data-testid="stFileUploader"] [data-testid="stFileChipDeleteBtn"] button svg,
    [data-testid="stFileUploader"] [data-testid="stFileChips"] button svg {{
        color: currentColor !important;
        fill: currentColor !important;
        stroke: none !important;
    }}
    [data-testid="stFileUploader"] [data-testid="stFileChips"] button [data-testid="stIconMaterial"] {{
        color: currentColor !important;
        font-family: 'Material Symbols Rounded' !important;
    }}
    @media (max-width: 640px) {{
        [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"] {{
            min-height: 195px !important;
            padding: 1.5rem 1rem !important;
        }}
        [data-testid="stFileUploader"] section[data-testid="stFileUploaderDropzone"]::before {{
            width: 48px !important;
            height: 48px !important;
            font-size: 28px !important;
        }}
        [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzoneInstructions"]::before {{
            font-size: 0.92rem !important;
        }}
    }}
    [data-testid="stFileChips"] {{ background: transparent !important; }}
    [data-testid="stFileChips"] > div > div {{ background: var(--bg-secondary) !important; border: 1px solid var(--gold-border) !important; border-radius: 10px !important; }}
    [data-testid="stFileChips"] > div > div > div {{ background: transparent !important; border: none !important; }}
    [data-testid="stFileChips"] [data-testid="stFileChip"], [data-testid="stFileChips"] [data-testid*="Chip"] {{ background: var(--bg-secondary) !important; border-color: var(--gold-border) !important; }}
    [data-testid="stFileChips"] span, [data-testid="stFileChips"] p, [data-testid="stFileChips"] small, [data-testid="stFileChips"] div {{ color: var(--text-primary) !important; }}
    [data-testid="stFileChips"] button {{ background: transparent !important; border: none !important; box-shadow: none !important; color: var(--text-secondary) !important; }}
    [data-testid="stFileChips"] button:hover {{ color: var(--gold) !important; }}

    /* Cards, Grids, Tables, Badges */
    .hero-wrap {{ margin: 0.2rem 0 1.0rem 0; }}
    .hero-head {{ display: flex; align-items: center; gap: 0.7rem; }}
    .hero-icon-box {{
        width: 38px; height: 38px; border-radius: 10px;
        background: var(--gold-tint); border: 1px solid var(--gold-border); color: var(--gold);
        display: flex; align-items: center; justify-content: center; flex-shrink: 0;
    }}
    .hero-title {{ font-size: 1.56rem; font-weight: 800; letter-spacing: -0.025em; margin: 0; color: var(--text-primary); }}
    .hero-desc {{ font-size: 0.89rem; color: var(--text-secondary); margin: 0.3rem 0 0 0; max-width: 760px; line-height: 1.5; }}

    .metric-grid {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 0.85rem; margin-bottom: 1.15rem; align-items: stretch; }}
    .metric-grid-4 {{ grid-template-columns: repeat(4, minmax(0, 1fr)); }}
    .metric-grid-3 {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }}
    @media (max-width: 1180px) {{ .metric-grid {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }} .metric-grid-4 {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
    @media (max-width: 680px) {{ .metric-grid, .metric-grid-4, .metric-grid-3 {{ grid-template-columns: 1fr; }} }}

    .glass-card, .metric-card, .doc-card {{
        background: var(--bg-card); border: 1px solid var(--border-subtle);
        border-radius: var(--radius-md); box-shadow: var(--shadow-card);
    }}
    .metric-card {{ padding: 1rem 1.05rem; display: flex; flex-direction: column; justify-content: space-between; min-height: 116px; transition: transform 0.14s ease, border-color 0.14s ease; }}
    .metric-card:hover, .doc-card:hover {{ transform: translateY(-2px); border-color: var(--gold-border); }}
    .metric-top {{ display: flex; align-items: center; justify-content: space-between; margin-bottom: 0.5rem; gap: 0.4rem; }}
    .metric-label {{ font-size: 0.68rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; color: var(--text-muted); }}
    .metric-icon {{ width: 28px; height: 28px; border-radius: 8px; display: inline-flex; align-items: center; justify-content: center; background: var(--gold-tint); border: 1px solid var(--gold-border); color: var(--gold); flex-shrink: 0; }}
    .metric-value {{ font-size: 1.22rem; font-weight: 700; color: var(--text-primary); word-break: break-word; line-height: 1.22; }}
    .metric-sub {{ font-size: 0.73rem; color: var(--text-secondary); margin-top: 0.25rem; }}
    .glass-card {{ padding: 1.15rem 1.25rem; margin-bottom: 0.9rem; }}
    .section-title {{ display: flex; align-items: center; gap: 0.48rem; font-size: 0.92rem; font-weight: 650; color: var(--text-primary); margin: 0.25rem 0 0.65rem 0; }}

    .kv-row {{ display: flex; align-items: center; justify-content: space-between; gap: 0.6rem; padding: 0.48rem 0; border-bottom: 1px solid var(--border-subtle); font-size: 0.83rem; }}
    .kv-row:last-child {{ border-bottom: none; padding-bottom: 0; }}
    .kv-key {{ color: var(--text-secondary); font-weight: 500; }}
    .kv-val {{ color: var(--text-primary); font-weight: 600; display: inline-flex; align-items: center; gap: 0.34rem; text-align: right; }}
    .dot {{ width: 6px; height: 6px; border-radius: 999px; display: inline-block; flex-shrink: 0; }}
    .dot-gold {{ background: var(--gold); }} .dot-neutral {{ background: var(--text-secondary); }} .dot-muted {{ background: var(--text-muted); }}
    .badge {{ display: inline-flex; align-items: center; gap: 0.32rem; padding: 0.22rem 0.6rem; border-radius: 999px; font-size: 0.71rem; font-weight: 600; white-space: nowrap; }}
    .badge-gold {{ color: var(--badge-ready-fg); background: var(--badge-ready-bg); border: 1px solid var(--badge-ready-bd); }}
    .badge-neutral {{ color: var(--badge-neutral-fg); background: var(--badge-neutral-bg); border: 1px solid var(--badge-neutral-bd); }}
    .badge-muted {{ color: var(--badge-muted-fg); background: var(--badge-muted-bg); border: 1px solid var(--badge-muted-bd); }}

    .profile-avatar-lg {{
        width: 58px; height: 58px; border-radius: 999px;
        background: linear-gradient(145deg, #C6A15B 0%, #A98543 100%);
        color: #101010; font-size: 1.25rem; font-weight: 800;
        display: flex; align-items: center; justify-content: center; flex-shrink: 0; box-shadow: var(--gold-shadow);
    }}
    .state-card {{
        background: var(--bg-card); border: 1px solid var(--border-subtle); border-radius: var(--radius-md);
        padding: 1.8rem 1.5rem; text-align: center; box-shadow: var(--shadow-card);
        display: flex; flex-direction: column; align-items: center; justify-content: center; margin-bottom: 0.85rem;
    }}
    .state-card.error {{ border-color: var(--gold-rich); background: var(--alert-bg); }}
    .state-icon {{ width: 44px; height: 44px; border-radius: 12px; margin: 0 auto 0.75rem auto; display: flex; align-items: center; justify-content: center; background: var(--gold-tint); border: 1px solid var(--gold-border); color: var(--gold); }}
    .state-title {{ font-size: 1rem; font-weight: 700; color: var(--text-primary); margin: 0 0 0.28rem 0; }}
    .state-desc {{ font-size: 0.85rem; color: var(--text-secondary); max-width: 520px; margin: 0; line-height: 1.52; }}

    .chat-row {{ display: flex; width: 100%; margin: 0.55rem 0 0.3rem 0; }}
    .chat-row-user {{ justify-content: flex-end; }}
    .chat-bubble-user {{ max-width: 78%; background: var(--gold-tint); border: 1px solid var(--gold-border); border-radius: 14px 14px 4px 14px; padding: 0.8rem 1rem; color: var(--text-primary); font-size: 0.92rem; line-height: 1.55; }}
    .chat-meta-user {{ display: flex; align-items: center; justify-content: flex-end; gap: 0.3rem; font-size: 0.67rem; font-weight: 700; color: var(--gold); margin-bottom: 0.22rem; text-transform: uppercase; letter-spacing: 0.08em; }}
    .chat-ai-header {{ display: inline-flex; align-items: center; gap: 0.45rem; margin-bottom: 0.28rem; }}
    .ai-avatar {{ width: 24px; height: 24px; border-radius: 7px; background: linear-gradient(145deg, #C6A15B, #A98543); display: inline-flex; align-items: center; justify-content: center; color: #101010; }}
    .ai-name {{ font-size: 0.74rem; font-weight: 700; letter-spacing: 0.04em; color: var(--text-primary); }}
    .source-strip {{ display: flex; flex-wrap: wrap; align-items: center; gap: 0.4rem; margin: 0.5rem 0 0.32rem 0; }}
    .source-label {{ font-size: 0.68rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.07em; color: var(--text-muted); }}
    .source-pill {{ display: inline-flex; align-items: center; gap: 0.34rem; padding: 0.22rem 0.62rem; border-radius: 999px; font-size: 0.74rem; font-weight: 500; color: var(--badge-ready-fg); background: var(--badge-ready-bg); border: 1px solid var(--badge-ready-bd); }}
    .source-score {{ color: var(--text-secondary); font-family: 'JetBrains Mono', monospace; font-size: 0.7rem; }}
    .chunk-box {{ border-left: 3px solid var(--gold); padding: 0.66rem 0.9rem; margin: 0.36rem 0 0.66rem 0; background: var(--bg-secondary); border-top: 1px solid var(--border-subtle); border-right: 1px solid var(--border-subtle); border-bottom: 1px solid var(--border-subtle); border-radius: 0 10px 10px 0; font-size: 0.85rem; line-height: 1.55; color: var(--text-primary); }}

    .saas-table-wrap {{ width: 100%; overflow-x: auto; background: var(--bg-card); border: 1px solid var(--border-subtle); border-radius: var(--radius-md); box-shadow: var(--shadow-card); margin-bottom: 0.9rem; }}
    .saas-table {{ width: 100%; border-collapse: collapse; font-size: 0.83rem; color: var(--text-primary); }}
    .saas-table thead th {{ background: var(--bg-table-head); color: var(--text-secondary); font-size: 0.68rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.08em; padding: 0.72rem 0.88rem; text-align: left; border-bottom: 1px solid var(--border-subtle); white-space: nowrap; }}
    .saas-table tbody tr {{ border-bottom: 1px solid var(--border-subtle); }}
    .saas-table tbody tr:last-child {{ border-bottom: none; }}
    .saas-table tbody tr:hover {{ background: var(--row-hover); }}
    .saas-table tbody td {{ padding: 0.68rem 0.88rem; vertical-align: middle; color: var(--text-primary); }}

    /* Buttons */
    .stButton > button, .stDownloadButton > button, .stFormSubmitButton > button,
    button[data-testid="stBaseButton-secondary"], button[data-testid="stBaseButton-secondaryFormSubmit"] {{
        border-radius: var(--radius-sm) !important; font-weight: 500 !important; font-size: 0.84rem !important;
        min-height: var(--btn-h) !important; padding: 0.45rem 0.95rem !important;
        border: 1px solid var(--border-strong) !important; background: var(--bg-card) !important; color: var(--text-primary) !important;
    }}
    .stButton > button:hover, .stDownloadButton > button:hover, .stFormSubmitButton > button:hover,
    button[data-testid="stBaseButton-secondary"]:hover, button[data-testid="stBaseButton-secondaryFormSubmit"]:hover {{
        border-color: var(--gold) !important; background: var(--bg-card-hover) !important;
    }}
    .stButton > button[kind="primary"], .stFormSubmitButton > button[kind="primary"],
    button[data-testid="stBaseButton-primary"], button[data-testid="stBaseButton-primaryFormSubmit"] {{
        background-color: #C6A15B !important;
        background-image: linear-gradient(145deg, #C6A15B 0%, #A98543 100%) !important;
        border: 1px solid #A98543 !important; color: var(--btn-primary-fg) !important;
        font-weight: 600 !important; box-shadow: var(--gold-shadow) !important; opacity: 1 !important;
    }}
    .stButton > button[kind="primary"] *, .stFormSubmitButton > button[kind="primary"] *,
    button[data-testid="stBaseButton-primary"] *, button[data-testid="stBaseButton-primaryFormSubmit"] * {{ color: var(--btn-primary-fg) !important; }}
    .stButton > button:disabled, button[data-testid="stBaseButton-secondary"]:disabled, button[data-testid="stBaseButton-primary"]:disabled {{
        opacity: 0.45 !important; cursor: not-allowed !important;
    }}

    /* Structured 4-Column Footer & Offscreen Anti-Spam Honeypot */
    .nexa-footer-wrap {{ margin-top: 2.3rem; padding-top: 1.15rem; border-top: 1px solid var(--border-subtle); }}
    .footer-heading {{
        font-size: 0.69rem; font-weight: 800; text-transform: uppercase; letter-spacing: 0.11em;
        color: var(--gold); margin: 0 0 0.4rem 0.25rem;
    }}
    .nexa-footer-copy {{ font-size: 0.74rem; color: var(--text-muted); margin-top: 0.9rem; padding-top: 0.75rem; border-top: 1px solid var(--border-subtle); text-align: center; }}
    .nexa-dev-attr {{ font-size: 0.74rem; color: var(--text-secondary); margin-top: 0.45rem; padding-bottom: 0.2rem; text-align: center; }}
    .nexa-dev-attr a {{ color: var(--gold); text-decoration: none; font-weight: 600; transition: opacity 0.15s ease, color 0.15s ease; }}
    .nexa-dev-attr a:hover {{ text-decoration: underline; opacity: 0.88; }}
    div[data-testid="stColumn"]:has(.footer-compact-marker) .stButton > button {{
        border: none !important; background: transparent !important; box-shadow: none !important;
        color: var(--text-secondary) !important; font-size: 0.8rem !important; font-weight: 500 !important;
        justify-content: center !important; text-align: center !important;
        min-height: 30px !important; padding: 0.2rem 0.5rem !important;
    }}
    div[data-testid="stColumn"]:has(.footer-compact-marker) .stButton > button:hover {{
        color: var(--gold) !important; background: transparent !important; border: none !important;
    }}
    .footer-compact-marker {{ display: none !important; }}
    div[data-testid="stColumn"]:has(.footer-col-marker) .stButton > button {{
        border: none !important; background: transparent !important; box-shadow: none !important;
        color: var(--text-secondary) !important; font-size: 0.8rem !important; font-weight: 500 !important;
        justify-content: flex-start !important; text-align: left !important;
        min-height: 30px !important; padding: 0.18rem 0.25rem !important;
    }}
    div[data-testid="stColumn"]:has(.footer-col-marker) .stButton > button > div {{
        justify-content: flex-start !important;
    }}
    div[data-testid="stColumn"]:has(.footer-col-marker) .stButton > button:hover {{
        color: var(--gold) !important; background: transparent !important; border: none !important;
    }}
    .footer-col-marker {{ display: none !important; }}
    div[data-testid="stElementContainer"]:has(.hp-marker),
    div[data-testid="stElementContainer"]:has(.hp-marker) + div[data-testid="stElementContainer"] {{
        position: absolute !important; left: -9999px !important; height: 0 !important; overflow: hidden !important; pointer-events: none !important;
    }}

    /* Inputs (BaseWeb + Streamlit 1.67 React Aria) */
    [data-testid="stTextInputRootElement"], div[data-baseweb="input"], div[data-baseweb="base-input"],
    .stTextInput input, .stTextArea textarea, .stNumberInput input, div[data-baseweb="select"] > div {{
        background-color: var(--bg-input) !important; color: var(--text-primary) !important;
        border-radius: var(--radius-sm) !important; font-size: 0.88rem !important;
    }}
    [data-testid="stTextInputRootElement"], div[data-baseweb="input"], .stTextArea textarea, div[data-baseweb="select"] > div {{
        border: 1px solid var(--border-strong) !important; min-height: var(--ctrl-h) !important; overflow: hidden !important;
    }}
    [data-testid="stTextInputRootElement"]:focus-within, div[data-baseweb="input"]:focus-within,
    .stTextArea textarea:focus, div[data-baseweb="select"] > div:focus-within {{
        border-color: var(--gold) !important; box-shadow: 0 0 0 3px var(--focus-ring) !important;
    }}
    [data-testid="stTextInputField"], .stTextInput input, .stNumberInput input {{
        border: none !important; box-shadow: none !important; background: transparent !important;
        color: var(--text-primary) !important; padding: 0.5rem 0.78rem !important; min-height: 40px !important;
    }}
    [data-testid="stTextInputField"]:disabled, .stTextInput input:disabled, .stTextArea textarea:disabled {{
        color: var(--text-secondary) !important; -webkit-text-fill-color: var(--text-secondary) !important;
        opacity: 1 !important; cursor: not-allowed !important;
    }}
    [data-testid="stTextInputRootElement"]:has(input:disabled) {{ background-color: var(--bg-secondary) !important; opacity: 0.84 !important; }}
    [data-testid="stTextInputRootElement"] > div {{ background: transparent !important; }}
    [data-testid="stTextInputRootElement"] button, div[data-baseweb="input"] button, [data-testid="stTextInput"] button {{
        background: transparent !important; border: none !important; box-shadow: none !important;
        color: var(--text-secondary) !important; min-height: 36px !important; height: 36px !important;
        padding: 0 0.55rem !important; border-radius: 8px !important;
    }}
    [data-testid="stTextInputRootElement"] button:hover, div[data-baseweb="input"] button:hover, [data-testid="stTextInput"] button:hover {{
        background: var(--row-hover) !important; color: var(--gold) !important;
    }}
    [data-testid="stTextInputRootElement"] button span, [data-testid="stTextInputRootElement"] button svg {{ fill: currentColor !important; color: inherit !important; }}
    [data-testid="InputInstructions"], [data-testid="InputInstructions"] span {{ color: var(--text-muted) !important; }}
    input::placeholder, textarea::placeholder {{ color: var(--text-muted) !important; opacity: 1 !important; }}
    [data-testid="stNumberInput"] button {{ background-color: var(--bg-secondary) !important; color: var(--text-primary) !important; border: none !important; border-left: 1px solid var(--border-subtle) !important; border-radius: 0 !important; min-height: 40px !important; }}
    [data-baseweb="menu"], [role="listbox"] {{ background: var(--bg-card) !important; border: 1px solid var(--border-strong) !important; }}
    [role="option"] {{ color: var(--text-primary) !important; }}
    [role="option"]:hover, [role="option"][aria-selected="true"] {{ background: var(--active-bg) !important; }}

    [data-testid="stBottom"], [data-testid="stBottom"] > div, [data-testid="stBottomBlockContainer"] {{ background: var(--bg-main) !important; }}
    [data-testid="stChatInput"] > div {{ background: var(--bg-input) !important; border: 1px solid var(--border-strong) !important; border-radius: 14px !important; }}
    [data-testid="stChatInput"] textarea {{ color: var(--text-primary) !important; background: transparent !important; }}
    [data-testid="stChatInput"] button {{ background: linear-gradient(145deg, #C6A15B, #A98543) !important; color: #101010 !important; border-radius: 10px !important; }}

    [data-testid="stVerticalBlockBorderWrapper"], div[data-testid="stExpander"], [data-testid="stForm"] {{
        background: var(--bg-card) !important; border-color: var(--border-subtle) !important; border-radius: var(--radius-md) !important;
    }}
    [data-testid="stForm"] {{ padding: 1.3rem 1.4rem !important; }}
    [data-testid="stAlert"], [data-testid="stAlertContainer"], div[data-baseweb="notification"] {{ background: var(--alert-bg) !important; border: 1px solid var(--alert-bd) !important; border-radius: var(--radius-md) !important; }}
    [data-testid="stAlert"] > div, [data-testid="stAlert"] [data-testid*="AlertContent"] {{ background: transparent !important; }}
    [data-testid="stAlert"] p, [data-testid="stAlert"] span {{ color: var(--text-primary) !important; }}
    [data-testid="stMarkdownContainer"] code {{ background: var(--gold-tint) !important; color: var(--badge-ready-fg) !important; border: 1px solid var(--gold-border) !important; border-radius: 6px !important; padding: 0.1rem 0.35rem !important; }}
    [role="tooltip"], [data-testid="stTooltipContent"], [data-baseweb="tooltip"] > div {{ background: var(--bg-card) !important; color: var(--text-primary) !important; border: 1px solid var(--border-strong) !important; pointer-events: none !important; }}
    [data-testid="stToast"] {{ background: var(--bg-card) !important; color: var(--text-primary) !important; border: 1px solid var(--gold-border) !important; border-radius: var(--radius-md) !important; box-shadow: var(--shadow-card) !important; }}
    [data-testid="stToast"] > div {{ background: transparent !important; border: none !important; box-shadow: none !important; }}
    [data-testid="stToast"] p, [data-testid="stToast"] span, [data-testid="stToast"] div {{ color: var(--text-primary) !important; }}
    [data-testid="stToast"] button {{ background: transparent !important; color: var(--text-secondary) !important; border: none !important; }}
    .stProgress > div > div > div > div {{ background: linear-gradient(90deg, #A98543, #C6A15B) !important; }}
    div[data-testid="stVegaLiteChart"] {{ background: var(--bg-card) !important; border: 1px solid var(--border-subtle) !important; border-radius: var(--radius-md) !important; padding: 0.75rem 0.85rem 0.4rem 0.85rem !important; }}
    [data-testid="stTabs"] button[aria-selected="true"] {{ color: var(--gold) !important; border-bottom-color: var(--gold) !important; }}
    [data-testid="stTabs"] button {{ color: var(--text-secondary) !important; }}
    [data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li, label {{ color: var(--text-primary); }}
    .stCaption, [data-testid="stCaptionContainer"] p {{ color: var(--text-secondary) !important; }}

    @media (prefers-reduced-motion: reduce) {{
        *, *::before, *::after {{ animation-duration: 0.01ms !important; animation-iteration-count: 1 !important; transition-duration: 0.01ms !important; scroll-behavior: auto !important; }}
    }}
</style>
"""


st.markdown(
    build_luxury_css(
        IS_DARK,
        authenticated=(current_user is not None),
        tour_active=bool(current_user is not None and st.session_state.tour_active),
    ),
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------------------
# Reusable UI Helpers
# ---------------------------------------------------------------------------
def status_badge(label: str, kind: str | None = None) -> str:
    txt = str(label or "Unknown")
    low = txt.lower()
    if kind is None:
        if "success" in low or low in {"pass", "ready", "loaded", "hit", "completed"}:
            kind = "gold"
        elif any(t in low for t in ("fail", "error", "unavailable", "miss", "empty", "not configured")):
            kind = "muted"
        else:
            kind = "neutral"
    dot_cls = {"gold": "dot-gold", "muted": "dot-muted"}.get(kind, "dot-neutral")
    badge_cls = {"gold": "badge-gold", "muted": "badge-muted"}.get(kind, "badge-neutral")
    return f'<span class="badge {badge_cls}"><span class="dot {dot_cls}"></span>{esc(txt)}</span>'


def render_gold_loader(message: str) -> None:
    st.markdown(
        f'<div class="gold-loader">'
        f'<div class="wave-bars"><span></span><span></span><span></span><span></span><span></span></div>'
        f'<span class="gold-loader-txt">{esc(message)}</span></div>',
        unsafe_allow_html=True,
    )


def render_page_hero(icon_name: str, title: str, description: str, help_text: str = "") -> None:
    help_html = f' <span title="{esc(help_text)}" style="color:var(--text-muted);cursor:help;font-size:0.9rem;">ⓘ</span>' if help_text else ""
    st.markdown(
        f'<div class="hero-wrap"><div class="hero-head">'
        f'<div class="hero-icon-box">{icon(icon_name, "currentColor", 18)}</div>'
        f'<h1 class="hero-title">{esc(title)}{help_html}</h1></div>'
        f'<p class="hero-desc">{esc(description)}</p></div>',
        unsafe_allow_html=True,
    )


def metric_card_html(label: str, value: str, sub: str = "", icon_name: str = "database") -> str:
    sub_html = f'<div class="metric-sub">{esc(sub)}</div>' if sub else ""
    return (
        f'<div class="metric-card"><div class="metric-top">'
        f'<span class="metric-label">{esc(label)}</span>'
        f'<span class="metric-icon">{icon(icon_name, "currentColor", 14)}</span></div>'
        f'<div class="metric-value">{esc(value)}</div>{sub_html}</div>'
    )


def render_empty_state(icon_name: str, title: str, description: str, min_height: str = "") -> None:
    style = f' style="min-height:{min_height};"' if min_height else ""
    st.markdown(
        f'<div class="state-card"{style}><div class="state-icon">{icon(icon_name, "currentColor", 20)}</div>'
        f'<div class="state-title">{esc(title)}</div><p class="state-desc">{esc(description)}</p></div>',
        unsafe_allow_html=True,
    )


def render_error_state(title: str, friendly_message: str, admin_details: str | None = None) -> None:
    logger.error("%s: %s | %s", title, friendly_message, admin_details or "")
    st.markdown(
        f'<div class="state-card error"><div class="state-icon">{icon("alert", "currentColor", 20)}</div>'
        f'<div class="state-title">{esc(title)}</div><p class="state-desc">{esc(friendly_message)}</p></div>',
        unsafe_allow_html=True,
    )
    if admin_details:
        with st.expander("Administrator diagnostics"):
            st.code(admin_details, language="text")


def render_sources_and_context(sources: list[dict[str, Any]], retrieved_chunks: list[dict[str, Any]]) -> None:
    if sources:
        items = []
        for src in sources:
            p = f" · p.{src['page_number']}" if src.get("page_number") is not None else ""
            sc = f'<span class="source-score">{src["best_score"]:.2f}</span>' if "best_score" in src else ""
            items.append(f'<span class="source-pill">{icon("file", "currentColor", 12)}<span>{esc(src["document_name"])}{esc(p)}</span>{sc}</span>')
        st.markdown(f'<div class="source-strip"><span class="source-label">Sources</span>{"".join(items)}</div>', unsafe_allow_html=True)
    if retrieved_chunks:
        with st.expander(f"Inspect Retrieved Context ({len(retrieved_chunks)} chunk(s))"):
            for ch in retrieved_chunks:
                p = f" · Page {ch['page_number']}" if ch.get("page_number") is not None else ""
                st.markdown(
                    f'<div style="display:flex;flex-wrap:wrap;justify-content:space-between;font-size:0.8rem;margin-top:0.2rem;">'
                    f'<span style="font-weight:600;">#{esc(ch["rank"])} — {esc(ch["document_name"])}{esc(p)}</span>'
                    f'<span style="color:var(--text-secondary);font-size:0.73rem;">ID: <code class="mono">{esc(ch["chunk_id"])}</code> · '
                    f'<span class="badge badge-gold">{ch["score"]:.4f}</span></span></div>'
                    f'<div class="chunk-box">{esc(ch["text"])}</div>',
                    unsafe_allow_html=True,
                )


def _render_lamp(user: UserProfile | None, key: str) -> None:
    evt = _pull_lamp(theme=st.session_state.theme, last_seq=st.session_state.lamp_last_seq, key=key, default=None)
    if isinstance(evt, dict) and isinstance(evt.get("toggle_seq"), int):
        _toggle_theme_once(evt["toggle_seq"], auth, user)


def _render_3d_knowledge_visual(variant: str = "hero") -> None:
    """Lightweight pure CSS 3D floating document panels visual (no large assets)."""
    if variant == "hero":
        html_block = (
            '<div class="scene-3d">'
            '<div class="gold-orbit"></div>'
            '<div class="float-doc left"><div style="color:var(--gold);">PDF · 14 pp.</div><div>Research Brief</div><div class="fd-bar g"></div><div class="fd-bar"></div></div>'
            '<div class="float-doc top-r"><div style="color:var(--gold);">TXT · Indexed</div><div>Key Notes</div><div class="fd-bar g"></div></div>'
            '<div class="float-doc right"><div style="color:var(--gold);">Verified Source</div><div>Page 4 · 0.89</div><div class="fd-bar g"></div><div class="fd-bar"></div></div>'
            '<div class="glass-core">'
            '<div class="glass-core-head">'
            '<span style="font-size:0.74rem;font-weight:800;letter-spacing:0.06em;color:var(--text-primary);">NEXADOCS</span>'
            '<div class="glass-dot-row"><span class="glass-dot"></span><span class="glass-dot"></span><span class="glass-dot"></span></div></div>'
            '<div style="font-size:0.68rem;color:var(--gold);font-weight:600;margin-bottom:0.42rem;">RETRIEVED KNOWLEDGE</div>'
            '<div class="glass-line gold med"></div>'
            '<div class="glass-line"></div>'
            '<div class="glass-line short"></div>'
            '<div style="margin-top:0.85rem;padding:0.5rem 0.68rem;border-radius:10px;background:var(--gold-tint);border:1px solid var(--gold-border);font-size:0.69rem;color:var(--text-primary);">'
            'Source-grounded answer ready</div>'
            '</div></div>'
        )
    else:
        sub_label = "PRIVATE WORKSPACE" if variant == "signin" else "NEW DIGITAL VAULT"
        html_block = (
            '<div class="scene-3d compact">'
            '<div class="gold-orbit" style="width:270px;height:270px;"></div>'
            '<div class="float-doc left" style="top:18%;"><div style="color:var(--gold);">Isolated</div><div>Vector Index</div><div class="fd-bar g"></div></div>'
            '<div class="float-doc right" style="bottom:16%;"><div style="color:var(--gold);">Private</div><div>Chat History</div><div class="fd-bar g"></div></div>'
            '<div class="glass-core" style="width:255px;height:195px;text-align:center;display:flex;flex-direction:column;justify-content:center;align-items:center;">'
            f'<div style="color:var(--gold);margin-bottom:0.45rem;">{_ICONS["vault"]}</div>'
            f'<div style="font-size:0.68rem;font-weight:800;letter-spacing:0.10em;color:var(--gold);">{sub_label}</div>'
            '<div style="font-size:0.8rem;color:var(--text-secondary);margin-top:0.25rem;">Your documents. Your knowledge. Intelligently connected.</div>'
            '</div></div>'
        )
    st.markdown(html_block, unsafe_allow_html=True)


def _scroll_to_tour_spotlight(step_idx: int) -> None:
    if st.session_state.last_scrolled_tour_step != step_idx:
        st.session_state.last_scrolled_tour_step = step_idx
        components.html(
            """<script>
            try {
                const el = window.parent.document.querySelector('.tour-marker');
                if (el && el.parentElement) { el.parentElement.scrollIntoView({behavior: 'smooth', block: 'start'}); }
            } catch (e) {}
            </script>""",
            height=0,
        )


def _tour_spotlight_container(step_page: str, label: str):
    """Return a real bordered container with a gold spotlight ring when active on this tour step."""
    if st.session_state.tour_active:
        idx = max(0, min(len(_TOUR_STEPS) - 1, int(st.session_state.tour_step)))
        if idx < 6 and _TOUR_STEPS[idx]["page"] == step_page:
            box = st.container(border=True)
            with box:
                st.markdown(
                    f'<div class="tour-marker"></div>'
                    f'<div class="tour-pill">{icon("compass", "#C6A15B", 12)}<span>Tour Focus · {esc(label)}</span></div>',
                    unsafe_allow_html=True,
                )
            return box
    return st.container()


# ---------------------------------------------------------------------------
# Shared Footer & Dedicated Info / Legal Pages
# ---------------------------------------------------------------------------
def render_footer(authenticated: bool) -> None:
    _render_footer_ui(
        authenticated=authenticated,
        start_tour=_start_tour,
        sign_out=lambda: _sign_out(auth),
    )


def render_info_page(page_key: str, authenticated: bool) -> None:
    _render_info_page_ui(
        page_key,
        authenticated=authenticated,
        auth=auth,
        user=current_user,
        render_hero=render_page_hero,
        render_loader=render_gold_loader,
        start_tour=_start_tour,
        sign_out=lambda: _sign_out(auth),
    )


# ---------------------------------------------------------------------------
# Dialogs: Permanent Delete Account (No early return before Cancel button!)
# ---------------------------------------------------------------------------
@st.dialog("Delete Account Permanently")
def _delete_account_dialog(user: UserProfile) -> None:
    st.warning("This action is permanent and cannot be undone.")
    st.write(
        "Deleting your account immediately removes:\n"
        "- Your profile and active sessions\n"
        "- All uploaded PDF and TXT files\n"
        "- Your document metadata, FAISS vector index, and evaluation results\n"
        "- Your entire chat history"
    )
    st.caption("External backups (if configured by your hosting administrator) follow your host's retention schedule.")
    if isinstance(auth, SupabaseAuthService):
        st.info(
            "Full deletion of a Supabase Auth account requires a server-side Edge Function using the "
            "`service_role` key (which is never exposed in the frontend). Use **Delete Local Workspace & Sign Out** "
            "below to remove locally cached documents/FAISS files now, or contact support to remove your auth account."
        )
        c1, c2 = st.columns(2)
        with c1:
            if st.button("Delete Local Workspace & Sign Out", type="primary", width="stretch", key="sb_del_local_ws"):
                try:
                    delete_user_workspace(user.user_id, settings)
                except Exception as exc:
                    logger.error("Workspace cleanup error for %s: %s", user.user_id, exc)
                get_user_pipeline.clear()
                _invalidate_user_caches()
                auth.revoke_session(_get_session_access_token())
                _clear_private_user_state()
                st.session_state.last_auth_notice = (
                    "Local workspace files removed and signed out. Contact support to finish removing your Supabase Auth account."
                )
                st.session_state.public_page = "signin"
                st.rerun()
        with c2:
            if st.button("Cancel", width="stretch", key="sb_del_cancel"):
                st.rerun()
        return

    pw = st.text_input("Re-enter your password to confirm", type="password", key="del_acct_pw")
    confirmed = st.checkbox("I understand that my account and all personal workspace data will be permanently deleted.", key="del_acct_chk")
    err_box = st.empty()
    c1, c2 = st.columns(2)
    with c1:
        if st.button("Delete My Account", type="primary", disabled=not (pw and confirmed), width="stretch", key="del_acct_confirm"):
            ok, msg = auth.delete_user_record(user.user_id, pw)
            if not ok:
                err_box.error(msg)
            else:
                try:
                    delete_user_workspace(user.user_id, settings)
                except Exception as exc:
                    logger.error("Workspace cleanup error for %s: %s", user.user_id, exc)
                get_user_pipeline.clear()
                _invalidate_user_caches()
                _clear_private_user_state()
                st.session_state.last_auth_notice = "Your account and workspace data have been permanently deleted."
                st.session_state.public_page = "signin"
                st.rerun()
    with c2:
        if st.button("Cancel", width="stretch", key="del_acct_cancel"):
            st.rerun()


# ---------------------------------------------------------------------------
# Interactive 7-Step Cross-Page Tour Guide Bar
# ---------------------------------------------------------------------------
def _tour_go_step(new_idx: int) -> None:
    bounded = max(0, min(len(_TOUR_STEPS) - 1, int(new_idx)))
    st.session_state.tour_step = bounded
    st.session_state.nav_page = _TOUR_STEPS[bounded]["page"]


def _tour_end(user_id: str, completed_toast: bool = False) -> None:
    auth.set_onboarding_completed(user_id, True)
    _invalidate_auth_profile_cache()
    st.session_state.tour_active = False
    st.session_state.tour_prompt_dismissed = True
    st.session_state.nav_page = "Dashboard"
    if completed_toast:
        st.toast("You're all set! Welcome to NexaDocs.")


def _render_tour_bar(user: UserProfile) -> None:
    step_idx = max(0, min(len(_TOUR_STEPS) - 1, int(st.session_state.tour_step)))
    step = _TOUR_STEPS[step_idx]
    total = len(_TOUR_STEPS)
    pct = int(((step_idx + 1) / total) * 100)
    example_html = f'<div class="chunk-box" style="margin:0.45rem 0 0.1rem 0;">{esc(step["example"])}</div>' if step["example"] else ""

    with st.container(border=True):
        st.markdown(
            f'<div class="tour-sticky-marker"></div>'
            f'<div class="tour-banner">'
            f'<div style="display:flex;align-items:center;justify-content:space-between;gap:0.65rem;flex-wrap:wrap;">'
            f'<div style="display:flex;align-items:center;gap:0.55rem;">'
            f'<span class="hero-icon-box" style="width:30px;height:30px;">{icon(step["icon"], "currentColor", 15)}</span>'
            f'<div><div style="font-size:0.94rem;font-weight:700;color:var(--text-primary);">{esc(step["title"])}</div>'
            f'<div style="font-size:0.72rem;color:var(--gold);font-weight:600;">Active Page: {esc(step["page"])}</div></div></div>'
            f'<span class="badge badge-gold">Step {step_idx + 1} of {total}</span></div>'
            f'<p style="font-size:0.85rem;color:var(--text-secondary);margin:0.4rem 0 0.05rem 0;line-height:1.48;">{esc(step["body"])}</p>'
            f'{example_html}'
            f'<div class="tour-progress-track"><div class="tour-progress-fill" style="width:{pct}%;"></div></div>'
            f'</div>',
            unsafe_allow_html=True,
        )

        c1, c2, c3, c4 = st.columns([1.0, 1.0, 1.4, 1.25], vertical_alignment="center")
        with c1:
            st.button(
                "Skip Tour",
                key="tour_skip",
                width="stretch",
                on_click=_tour_end,
                args=(user.user_id, False),
            )
        with c2:
            st.button(
                "Back",
                key="tour_back",
                disabled=(step_idx == 0),
                width="stretch",
                on_click=_tour_go_step,
                args=(step_idx - 1,),
            )
        with c3:
            st.markdown(
                f'<div style="text-align:center;font-size:0.75rem;color:var(--text-muted);font-weight:600;">'
                f'Step {step_idx + 1} of {total}</div>',
                unsafe_allow_html=True,
            )
        with c4:
            if step_idx < total - 1:
                st.button(
                    "Next",
                    key="tour_next",
                    type="primary",
                    width="stretch",
                    on_click=_tour_go_step,
                    args=(step_idx + 1,),
                )
            else:
                st.button(
                    "Finish Tour",
                    key="tour_finish",
                    type="primary",
                    width="stretch",
                    on_click=_tour_end,
                    args=(user.user_id, True),
                )

    if step_idx < total - 1:
        _scroll_to_tour_spotlight(step_idx)


# ---------------------------------------------------------------------------
# UNAUTHENTICATED PUBLIC VIEWS: Separate Landing, Sign In, Registration & Info
# ---------------------------------------------------------------------------
def _render_public_header(show_nav_links: bool) -> None:
    if show_nav_links:
        c_logo, c_links, c_si, c_lamp = st.columns([2.2, 2.7, 1.0, 0.95], vertical_alignment="center")
        with c_logo:
            st.markdown(
                f'<div style="display:flex;align-items:center;gap:0.65rem;">'
                f'<div class="brand-mark">{icon("logo", "#101010", 18)}</div>'
                f'<div><div class="brand-title">NexaDocs</div>'
                f'<div class="brand-sub">Intelligent Document Workspace</div></div></div>',
                unsafe_allow_html=True,
            )
        with c_links:
            st.markdown(
                '<div class="pub-nav-links">'
                '<a class="pub-nav-link" href="#home-top">Home</a>'
                '<a class="pub-nav-link" href="#features">Features</a>'
                '<a class="pub-nav-link" href="#how-it-works">How It Works</a>'
                '</div>',
                unsafe_allow_html=True,
            )
        with c_si:
            if st.button("Sign In", type="primary", width="stretch", key="pub_hdr_signin"):
                st.session_state.public_page = "signin"
                st.rerun()
        with c_lamp:
            _render_lamp(None, key="pub_landing_lamp")
    else:
        c_logo, c_back, c_lamp = st.columns([3.8, 1.4, 0.95], vertical_alignment="center")
        with c_logo:
            st.markdown(
                f'<div style="display:flex;align-items:center;gap:0.65rem;">'
                f'<div class="brand-mark">{icon("logo", "#101010", 18)}</div>'
                f'<div><div class="brand-title">NexaDocs</div>'
                f'<div class="brand-sub">Your documents. Your knowledge. Intelligently connected.</div></div></div>',
                unsafe_allow_html=True,
            )
        with c_back:
            if st.button("← Back to Home", width="stretch", key="pub_hdr_home"):
                st.session_state.public_page = "landing"
                st.rerun()
        with c_lamp:
            _render_lamp(None, key="pub_auth_lamp")


def render_public_landing() -> None:
    st.markdown('<div id="home-top"></div>', unsafe_allow_html=True)
    _render_public_header(show_nav_links=True)
    scroll_target = st.session_state.get("landing_scroll_target")
    if scroll_target in ("features", "how-it-works"):
        st.session_state.landing_scroll_target = None
        components.html(
            f"<script>try {{ const el = window.parent.document.getElementById('{scroll_target}'); if (el) el.scrollIntoView({{behavior:'smooth', block:'start'}}); }} catch(e) {{}}</script>",
            height=0,
        )
    st.markdown('<div style="height:0.9rem;"></div>', unsafe_allow_html=True)

    # Hero Section (NO login form embedded on landing page!)
    hc1, hc2 = st.columns([1.15, 1.0], gap="large", vertical_alignment="center")
    with hc1:
        st.markdown(
            '<h1 class="lp-title">Turn your documents into intelligent conversations.</h1>'
            '<div class="lp-tag">Your documents. Your knowledge. Intelligently connected.</div>'
            '<p class="lp-desc">Upload your documents, discover relevant information and get answers with AI-powered document retrieval.</p>',
            unsafe_allow_html=True,
        )
        b1, b2, _ = st.columns([1.2, 1.25, 1.1], vertical_alignment="center")
        with b1:
            if st.button("Get Started", type="primary", icon=":material/arrow_forward:", width="stretch", key="lp_get_started"):
                st.session_state.public_page = "signup"
                st.rerun()
        with b2:
            st.markdown('<a class="nexa-anchor-btn" href="#features" style="width:100%;">Explore Features</a>', unsafe_allow_html=True)
        st.markdown(
            '<div style="display:flex;flex-wrap:wrap;gap:0.65rem;margin-top:0.75rem;">'
            '<a class="nexa-anchor-btn" href="https://rag-nexadocs.streamlit.app/" target="_blank" rel="noopener noreferrer" '
            'style="border-color:var(--gold);color:var(--gold) !important;">Live Demo ↗</a>'
            '<a class="nexa-anchor-btn" href="https://github.com/prathyushcm/NexaDocs" target="_blank" rel="noopener noreferrer">'
            'GitHub Source Code ↗</a>'
            '</div>',
            unsafe_allow_html=True,
        )
    with hc2:
        _render_3d_knowledge_visual("hero")

    # Features Section
    st.markdown(
        '<div id="features" class="lp-section-head">'
        '<div class="lp-section-kicker">Features</div>'
        '<h2 class="lp-section-title">Built for trustworthy document intelligence</h2>'
        '<p class="lp-section-sub">Every component connects your private files to verifiable, source-cited answers.</p></div>'
        '<div class="feat-grid">'
        f'<div class="feat-card">{icon("shield", "#C6A15B", 18)}<div class="feat-title">Isolated Private Workspaces</div><p class="feat-desc">Each account maintains its own document directory, FAISS vector index, chat history, and evaluation records.</p></div>'
        f'<div class="feat-card">{icon("layers", "#C6A15B", 18)}<div class="feat-title">Digital Document Vault</div><p class="feat-desc">Drag and drop or browse PDF and TXT files with size checks, duplicate detection, and live processing stages.</p></div>'
        f'<div class="feat-card">{icon("database", "#C6A15B", 18)}<div class="feat-title">Semantic Vector Retrieval</div><p class="feat-desc">Dense embeddings and FAISS cosine similarity search find relevant passages beyond exact keyword matches.</p></div>'
        f'<div class="feat-card">{icon("file", "#C6A15B", 18)}<div class="feat-title">Source Citations &amp; Chunks</div><p class="feat-desc">Every answer displays source document names, page numbers, similarity scores, and expandable text excerpts.</p></div>'
        f'<div class="feat-card">{icon("chart", "#C6A15B", 18)}<div class="feat-title">Transparent Evaluation</div><p class="feat-desc">Measure retrieval hit rate, keyword coverage, token F1, and grounding against your indexed documents.</p></div>'
        f'<div class="feat-card">{icon("compass", "#C6A15B", 18)}<div class="feat-title">Guided Interactive Tour</div><p class="feat-desc">A step-by-step walkthrough navigates across every workspace page so new users feel confident immediately.</p></div>'
        '</div>',
        unsafe_allow_html=True,
    )

    # How It Works Section
    st.markdown(
        '<div id="how-it-works" class="lp-section-head">'
        '<div class="lp-section-kicker">How It Works</div>'
        '<h2 class="lp-section-title">From upload to verified answer</h2>'
        '<p class="lp-section-sub">A transparent Retrieval-Augmented Generation workflow you can inspect end to end.</p></div>'
        '<div class="step-grid">'
        '<div class="step-card"><div class="step-num">01 · SIGN UP</div><div class="feat-title">Create your workspace</div><p class="feat-desc">Register an account to unlock your isolated NexaDocs workspace and guided tour.</p></div>'
        '<div class="step-card"><div class="step-num">02 · UPLOAD</div><div class="feat-title">Transfer to the vault</div><p class="feat-desc">Drop PDF or TXT documents. Text is extracted, cleaned, chunked, embedded, and indexed.</p></div>'
        '<div class="step-card"><div class="step-num">03 · ASK</div><div class="feat-title">Converse with context</div><p class="feat-desc">Ask questions naturally. Relevant passages are retrieved and grounded into concise answers.</p></div>'
        '<div class="step-card"><div class="step-num">04 · VERIFY</div><div class="feat-title">Audit every citation</div><p class="feat-desc">Inspect exact page references, similarity scores, and benchmark metrics in Evaluation.</p></div>'
        '</div>',
        unsafe_allow_html=True,
    )

    # Illustrative Product Preview (explicitly labeled as UI preview, not fake live data)
    st.markdown(
        '<div class="lp-section-head">'
        '<div class="lp-section-kicker">Product Preview · Illustrative UI Example</div>'
        '<h2 class="lp-section-title">Clean Q&amp;A with verifiable citations</h2></div>'
        '<div class="glass-card" style="max-width:860px;margin:0 auto;">'
        '<div class="chat-row chat-row-user"><div class="chat-bubble-user">'
        '<div class="chat-meta-user"><span>Example Question</span></div>'
        '<div>What are the main objectives outlined in the project report?</div></div></div>'
        f'<div class="chat-ai-header"><span class="ai-avatar">{icon("logo", "#101010", 13)}</span><span class="ai-name">NexaDocs AI</span></div>'
        '<div class="chunk-box" style="border-left-width:3px;">'
        'Based on your uploaded document, the workspace answers questions strictly from retrieved excerpts and lists each cited page and similarity score directly below the response so you can verify every claim.'
        '</div>'
        '<div class="source-strip"><span class="source-label">Sources</span>'
        f'<span class="source-pill">{icon("file", "currentColor", 12)}<span>sample_report.pdf · p.2</span><span class="source-score">0.84</span></span>'
        f'<span class="source-pill">{icon("file", "currentColor", 12)}<span>objectives_notes.txt</span><span class="source-score">0.78</span></span>'
        '</div></div>',
        unsafe_allow_html=True,
    )

    st.markdown('<div style="height:1.1rem;"></div>', unsafe_allow_html=True)
    _, cta_c, _ = st.columns([1.8, 1.4, 1.8])
    with cta_c:
        if st.button("Create Your Free Workspace", type="primary", width="stretch", key="lp_bottom_cta"):
            st.session_state.public_page = "signup"
            st.rerun()

    render_footer(authenticated=False)


def render_signin_page() -> None:
    _render_public_header(show_nav_links=False)
    st.markdown('<div style="height:1.1rem;"></div>', unsafe_allow_html=True)

    if st.session_state.get("last_auth_notice"):
        st.info(st.session_state.last_auth_notice)
        st.session_state.last_auth_notice = None

    c_form, c_vis = st.columns([1.0, 1.1], gap="large", vertical_alignment="center")
    with c_form:
        with st.container(border=True):
            st.markdown(
                '<h1 style="font-size:1.65rem;font-weight:800;margin:0 0 0.25rem 0;color:var(--text-primary);">Welcome back to NexaDocs</h1>'
                '<p style="font-size:0.88rem;color:var(--text-secondary);margin:0 0 1rem 0;">Sign in to access your private document workspace.</p>',
                unsafe_allow_html=True,
            )
            with st.form("signin_form"):
                si_email = st.text_input("Email address", placeholder="you@example.com")
                si_pw = st.text_input("Password", type="password", placeholder="Enter your password")
                remember = st.checkbox("Keep me signed in (session memory)", value=True)
                submitted = st.form_submit_button("Sign In", type="primary", width="stretch")

            if submitted:
                loader = st.empty()
                with loader.container():
                    render_gold_loader("Signing you in to NexaDocs...")
                if isinstance(auth, SupabaseAuthService):
                    ok, msg, bundle, profile = auth.authenticate_user_session(si_email, si_pw)
                    token = bundle["access_token"] if bundle else None
                else:
                    ok, msg, token, profile = auth.authenticate_user(si_email, si_pw, remember=remember)
                    bundle = None
                loader.empty()
                if ok and token and profile:
                    st.session_state.auth_token = token
                    st.session_state.supabase_session = bundle
                    st.session_state.theme = profile.theme_preference
                    st.query_params["theme"] = profile.theme_preference
                    if "s" in st.query_params:
                        del st.query_params["s"]
                    st.session_state.messages = auth.load_chat_history(profile.user_id)
                    st.session_state.messages_loaded_for = profile.user_id
                    st.session_state.tour_active = False
                    st.session_state.tour_step = 0
                    st.session_state.tour_prompt_dismissed = False
                    st.session_state.nav_page = "Dashboard"
                    st.rerun()
                else:
                    st.error(msg)

            if isinstance(auth, SupabaseAuthService):
                with st.expander("Forgot password?"):
                    with st.form("reset_pw_form"):
                        rp_email = st.text_input("Account email address", placeholder="you@example.com", key="rp_email")
                        rp_send = st.form_submit_button("Send Password Reset Email", width="stretch")
                    if rp_send:
                        r_ok, r_msg = auth.send_password_reset_email(rp_email)
                        if r_ok:
                            st.success(r_msg)
                        else:
                            st.error(r_msg)

            st.markdown('<div style="height:0.35rem;"></div>', unsafe_allow_html=True)
            if st.button("Don't have an account? Create one.", width="stretch", key="si_to_signup"):
                st.session_state.public_page = "signup"
                st.rerun()

    with c_vis:
        _render_3d_knowledge_visual("signin")

    render_footer(authenticated=False)


def render_signup_page() -> None:
    _render_public_header(show_nav_links=False)
    st.markdown('<div style="height:1.1rem;"></div>', unsafe_allow_html=True)

    c_form, c_vis = st.columns([1.0, 1.1], gap="large", vertical_alignment="center")
    with c_form:
        with st.container(border=True):
            st.markdown(
                '<h1 style="font-size:1.65rem;font-weight:800;margin:0 0 0.25rem 0;color:var(--text-primary);">Create your NexaDocs account</h1>'
                '<p style="font-size:0.88rem;color:var(--text-secondary);margin:0 0 1rem 0;">Launch a private workspace for your PDF and TXT documents.</p>',
                unsafe_allow_html=True,
            )
            with st.form("signup_form"):
                su_name = st.text_input("Full name", placeholder="Alex Morgan")
                su_email = st.text_input("Email address", placeholder="you@example.com")
                su_pw = st.text_input("Password", type="password", placeholder="Min 8 chars, upper, lower & number")
                su_pw2 = st.text_input("Confirm password", type="password", placeholder="Re-enter your password")
                ack_policy = st.checkbox(
                    f"I have read and acknowledge the Privacy Policy (v{PRIVACY_POLICY_VERSION}) and Terms of Service.",
                    value=False,
                )
                created = st.form_submit_button("Create Account", type="primary", width="stretch")

            pl1, pl2 = st.columns(2)
            with pl1:
                if st.button("Read Privacy Policy", key="su_read_priv", width="stretch"):
                    st.session_state.public_page = "privacy"
                    st.rerun()
            with pl2:
                if st.button("Read Terms of Service", key="su_read_terms", width="stretch"):
                    st.session_state.public_page = "terms"
                    st.rerun()

            st.caption("Password requires 8+ characters with an uppercase letter, lowercase letter, and number.")
            if created:
                if not ack_policy:
                    st.error(f"Please acknowledge the Privacy Policy (v{PRIVACY_POLICY_VERSION}) and Terms of Service to create an account.")
                else:
                    loader = st.empty()
                    with loader.container():
                        render_gold_loader("Creating your private NexaDocs workspace...")
                    ok, msg, _ = auth.register_user(
                        su_name,
                        su_email,
                        su_pw,
                        su_pw2,
                        accepted_privacy_version=PRIVACY_POLICY_VERSION,
                        accepted_terms=True,
                    )
                    loader.empty()
                    if ok:
                        st.session_state.last_auth_notice = msg
                        st.session_state.public_page = "signin"
                        st.rerun()
                    else:
                        st.error(msg)

            st.markdown('<div style="height:0.35rem;"></div>', unsafe_allow_html=True)
            if st.button("Already have an account? Sign in.", width="stretch", key="su_to_signin"):
                st.session_state.public_page = "signin"
                st.rerun()

    with c_vis:
        _render_3d_knowledge_visual("signup")

    render_footer(authenticated=False)


def render_reset_password_page() -> None:
    _render_public_header(show_nav_links=False)
    st.markdown('<div style="height:1.1rem;"></div>', unsafe_allow_html=True)

    recovery_bundle = st.session_state.get("recovery_session")
    recovery_error = st.session_state.get("recovery_error")
    is_expired = False
    if recovery_bundle and recovery_bundle.get("expires_at"):
        is_expired = float(recovery_bundle["expires_at"]) <= time.time()

    c_form, c_vis = st.columns([1.0, 1.1], gap="large", vertical_alignment="center")
    with c_form:
        with st.container(border=True):
            st.markdown(
                '<h1 style="font-size:1.65rem;font-weight:800;margin:0 0 0.25rem 0;color:var(--text-primary);">Set a new password</h1>'
                '<p style="font-size:0.88rem;color:var(--text-secondary);margin:0 0 1rem 0;">Choose a strong new password for your NexaDocs account.</p>',
                unsafe_allow_html=True,
            )

            if not isinstance(auth, SupabaseAuthService):
                st.info("Password recovery via email is available when Supabase Authentication is enabled.")
                if st.button("Back to Sign In", type="primary", width="stretch", key="rp_back_local"):
                    st.session_state.public_page = "signin"
                    st.rerun()
            elif not recovery_bundle or is_expired or recovery_error:
                st.error(
                    recovery_error
                    or "Your password reset link is invalid or has expired. Please request a new reset email from Sign In."
                )
                if st.button("Back to Sign In", type="primary", width="stretch", key="rp_back_expired"):
                    st.session_state.recovery_session = None
                    st.session_state.recovery_error = None
                    st.session_state.public_page = "signin"
                    st.rerun()
            else:
                with st.form("set_new_password_form"):
                    new_pw = st.text_input("New password", type="password", placeholder="Min 8 chars, upper, lower & number")
                    confirm_pw = st.text_input("Confirm new password", type="password", placeholder="Re-enter your new password")
                    update_btn = st.form_submit_button("Update Password", type="primary", width="stretch")
                st.caption("Password requires 8+ characters with an uppercase letter, lowercase letter, and number.")

                if update_btn:
                    loader = st.empty()
                    with loader.container():
                        render_gold_loader("Updating your password...")
                    ok, msg = auth.update_password(new_pw, confirm_pw, recovery_bundle)
                    loader.empty()
                    if ok:
                        st.session_state.recovery_session = None
                        st.session_state.recovery_error = None
                        st.session_state.last_auth_notice = msg
                        st.session_state.public_page = "signin"
                        st.rerun()
                    else:
                        if any(k in msg.lower() for k in ("expired", "invalid", "missing")):
                            st.session_state.recovery_session = None
                            st.session_state.recovery_error = msg
                            st.rerun()
                        st.error(msg)

                st.markdown('<div style="height:0.35rem;"></div>', unsafe_allow_html=True)
                if st.button("Cancel and return to Sign In", width="stretch", key="rp_cancel"):
                    st.session_state.recovery_session = None
                    st.session_state.recovery_error = None
                    st.session_state.public_page = "signin"
                    st.rerun()

    with c_vis:
        _render_3d_knowledge_visual("signin")

    render_footer(authenticated=False)


# Gate all protected workspace pages behind verified server-side session
if current_user is None:
    pub = st.session_state.public_page
    if pub == "signin":
        render_signin_page()
    elif pub == "signup":
        render_signup_page()
    elif pub == "reset_password":
        render_reset_password_page()
    elif pub in INFO_PAGES:
        _render_public_header(show_nav_links=False)
        render_info_page(pub, authenticated=False)
        render_footer(authenticated=False)
    else:
        render_public_landing()
    st.stop()


# ---------------------------------------------------------------------------
# Authenticated Workspace Initialization (Isolated per Verified User ID)
# ---------------------------------------------------------------------------
user = current_user
if st.session_state.messages_loaded_for != user.user_id:
    st.session_state.messages = auth.load_chat_history(user.user_id)
    st.session_state.messages_loaded_for = user.user_id

# Keep active sidebar highlight locked to active tour step before rendering sidebar
if st.session_state.tour_active:
    _t_idx = max(0, min(len(_TOUR_STEPS) - 1, int(st.session_state.tour_step)))
    st.session_state.nav_page = _TOUR_STEPS[_t_idx]["page"]

cfg_key = (user.pref_chunk_size, user.pref_chunk_overlap, user.pref_top_k, user.pref_min_score)
if USE_PGVECTOR:
    from src.rag.rag_pipeline import RAGPipeline
    from src.vectorstore.pgvector_store import PgVectorStore

    _pg_store = PgVectorStore(
        user_id=user.user_id,
        model_name=settings.embedding_model_name,
        dimension=settings.embedding_dimension,
        token_provider=_get_session_access_token,
    )
    _pg_cfg = build_user_config(
        user.user_id,
        settings,
        top_k=user.pref_top_k,
        min_similarity_score=user.pref_min_score,
        chunk_size=user.pref_chunk_size,
        chunk_overlap=user.pref_chunk_overlap,
    )
    pipeline = RAGPipeline(
        config=_pg_cfg,
        embedding_model=get_shared_embedding_model(),
        vector_store=_pg_store,
    )
    _pg_cache_key = (user.user_id, st.session_state.kb_version, cfg_key)
    if st.session_state.pg_docs_key != _pg_cache_key:
        st.session_state.pg_docs_cache = pipeline.list_documents()
        st.session_state.pg_docs_key = _pg_cache_key
    docs_cache = st.session_state.pg_docs_cache
    if st.session_state.pg_stats_key != _pg_cache_key:
        # Derive dashboard metrics from the already-fetched docs list (1 HTTPS call instead of 4!)
        indexed_docs = [d for d in docs_cache if d.get("status") == "Successfully indexed"]
        failed_docs = [d for d in docs_cache if d.get("status") in ("Failed", "failed")]
        total_chunks = sum(int(d.get("num_chunks") or 0) for d in docs_cache)
        active_model = str(getattr(pipeline.llm_client, "model", pipeline.config.ollama_model))
        st.session_state.pg_stats_cache = {
            "total_documents": len(docs_cache),
            "indexed_documents": len(indexed_docs),
            "failed_documents": len(failed_docs),
            "total_chunks": total_chunks,
            "vector_db_ready": len(indexed_docs) > 0 and total_chunks > 0,
            "vector_db_dimension": int(settings.embedding_dimension),
            "vector_backend": "pgvector",
            "embedding_model": pipeline.config.embedding_model_name,
            "llm_provider": pipeline.llm_provider,
            "llm_model": active_model,
            "ollama_model": active_model,
            "ollama_base_url": pipeline.config.ollama_base_url,
            "chunk_size": pipeline.config.chunk_size,
            "chunk_overlap": pipeline.config.chunk_overlap,
            "top_k": pipeline.config.top_k,
        }
        st.session_state.pg_stats_key = _pg_cache_key
    stats = st.session_state.pg_stats_cache
else:
    pipeline = get_user_pipeline(user.user_id, user.pref_top_k, user.pref_min_score, user.pref_chunk_size, user.pref_chunk_overlap)
    stats = _cached_user_stats(user.user_id, st.session_state.kb_version, cfg_key)
    docs_cache = _cached_user_docs(user.user_id, st.session_state.kb_version, cfg_key)


def _get_active_docs() -> list[dict[str, Any]]:
    if USE_PGVECTOR:
        return list(st.session_state.pg_docs_cache or [])
    return _cached_user_docs(user.user_id, st.session_state.kb_version, cfg_key)


def _llm_status() -> tuple[str, str]:
    if pipeline.llm_provider == "gemini":
        from src.llm.gemini_client import is_gemini_configured

        if not is_gemini_configured():
            return ("Not configured", "muted")
    elif not (pipeline.config.ollama_base_url or "").strip():
        return ("Not configured", "muted")
    st_obj = st.session_state.ollama_status
    if st_obj is None:
        return ("Standby", "neutral")
    if st_obj.running and st_obj.model_available:
        return ("Ready", "gold")
    return ("Service unavailable", "muted")


llm_label, llm_kind = _llm_status()


# ---------------------------------------------------------------------------
# Fixed Left Sidebar (Zero Collapse Button + Persistent Product Tour Entry)
# ---------------------------------------------------------------------------
with st.sidebar:
    st.markdown(
        f'<div class="sb-brand">'
        f'<div class="brand-mark">{icon("logo", "#101010", 18)}</div>'
        f'<div><div class="brand-title">NexaDocs</div>'
        f'<div class="brand-sub">Document Intelligence</div></div></div>',
        unsafe_allow_html=True,
    )
    st.markdown('<div class="sb-section-label">Workspace</div>', unsafe_allow_html=True)
    for page_key, label, mat_icon in NAV_PAGES:
        active = st.session_state.nav_page == page_key
        st.button(
            label,
            key=f"sb_nav_{page_key}",
            icon=mat_icon,
            type="primary" if active else "secondary",
            width="stretch",
            on_click=_navigate_to,
            args=(page_key,),
        )

    st.markdown("---")
    st.markdown('<div class="sb-section-label">Guide</div>', unsafe_allow_html=True)
    st.button(
        "Product Tour",
        key="sb_product_tour",
        icon=":material/explore:",
        type="secondary",
        width="stretch",
        on_click=_start_tour,
    )

    st.markdown("---")
    st.markdown('<div class="sb-section-label">Monitoring</div>', unsafe_allow_html=True)
    vb = status_badge("Ready" if stats["vector_db_ready"] else "Empty", "gold" if stats["vector_db_ready"] else "muted")
    lb = status_badge(llm_label, llm_kind)
    st.markdown(
        f'<div class="kv-row" style="font-size:0.78rem;"><span class="kv-key">Vector DB</span><span>{vb}</span></div>'
        f'<div class="kv-row" style="font-size:0.78rem;"><span class="kv-key">LLM</span><span>{lb}</span></div>',
        unsafe_allow_html=True,
    )


# ---------------------------------------------------------------------------
# Authenticated Topbar: Title + Help + Circular Profile Avatar + Pull-Cord Lamp
# ---------------------------------------------------------------------------
def render_topbar() -> None:
    page_titles = {
        "about": "About NexaDocs",
        "help": "Help Center",
        "how_to_use": "How to Use NexaDocs",
        "privacy": "Privacy Policy",
        "terms": "Terms of Service",
        "contact": "Contact / Support",
    }
    display_title = page_titles.get(st.session_state.nav_page, st.session_state.nav_page)
    c_bar, c_help, c_av, c_lamp = st.columns([4.75, 0.52, 0.52, 0.95], vertical_alignment="center")
    with c_bar:
        db_b = status_badge("Vector DB Ready" if stats["vector_db_ready"] else "Vector DB Empty", "gold" if stats["vector_db_ready"] else "muted")
        llm_b = status_badge(f"LLM: {llm_label}", llm_kind)
        st.markdown(
            f'<div class="topbar">'
            f'<div><div class="topbar-title">{esc(display_title)}</div>'
            f'<div class="topbar-sub">{esc(user.full_name)} · Private Workspace</div></div>'
            f'<div class="topbar-right">{db_b}{llm_b}</div></div>',
            unsafe_allow_html=True,
        )
    with c_help:
        if st.button("", key="hdr_help_btn", icon=":material/help:", help="Help Center", width="stretch"):
            st.session_state.nav_page = "help"
            st.rerun()
    with c_av:
        st.markdown('<span class="avatar-anchor"></span>', unsafe_allow_html=True)
        with st.popover(user.initials, help=f"{user.full_name} · Account menu"):
            st.markdown(f"**{user.full_name}**\n\n`{user.email}`")
            st.markdown("---")
            if st.button("Profile", icon=":material/person:", width="stretch", key="pop_profile"):
                st.session_state.nav_page = "Settings"
                st.rerun()
            if st.button("Account Settings", icon=":material/settings:", width="stretch", key="pop_settings"):
                st.session_state.nav_page = "Settings"
                st.rerun()
            if st.button("Sign Out", icon=":material/logout:", width="stretch", key="pop_signout"):
                _sign_out(auth)
    with c_lamp:
        _render_lamp(user, key="global_pull_lamp")


def _delete_doc_with_confirm(doc_id: str, state_key: str, prefix: str) -> None:
    if st.session_state.get(state_key) == doc_id:
        c1, c2 = st.columns(2)
        with c1:
            if st.button("Confirm Delete", key=f"{prefix}_y_{doc_id}", type="primary", width="stretch"):
                if USE_PGVECTOR and cloud_store is not None:
                    ok, msg, _ = cloud_store.delete_document(user.user_id, doc_id)
                else:
                    ok, msg = pipeline.remove_document(doc_id)
                st.session_state[state_key] = None
                if ok:
                    _invalidate_user_caches()
                    _refresh_cloud_docs()
                    st.toast(msg)
                    st.rerun()
                else:
                    render_error_state("Could not remove document", msg)
        with c2:
            if st.button("Cancel", key=f"{prefix}_n_{doc_id}", width="stretch"):
                st.session_state[state_key] = None
                st.rerun()
    else:
        if st.button("Delete", key=f"{prefix}_d_{doc_id}", icon=":material/delete:", width="stretch"):
            st.session_state[state_key] = doc_id
            st.rerun()


# ---------------------------------------------------------------------------
# PAGE 1: DASHBOARD
# ---------------------------------------------------------------------------
def render_dashboard_page() -> None:
    first_name = user.full_name.split()[0] if user.full_name.strip() else "there"
    render_page_hero("dashboard", f"Welcome back, {first_name}", "Your documents. Your knowledge. Intelligently connected.")

    # First-time welcome prompt on Dashboard (compact, non-intrusive)
    if (not user.onboarding_completed) and (not st.session_state.tour_active) and (not st.session_state.tour_prompt_dismissed):
        with st.container(border=True):
            wc1, wc2, wc3 = st.columns([3.8, 1.1, 0.85], vertical_alignment="center")
            with wc1:
                st.markdown(
                    f'<div style="display:flex;align-items:center;gap:0.6rem;">'
                    f'{icon("compass", "#C6A15B", 18)}'
                    f'<span style="font-size:0.9rem;font-weight:600;color:var(--text-primary);">New to NexaDocs? Take a quick tour to learn how everything works.</span></div>',
                    unsafe_allow_html=True,
                )
            with wc2:
                if st.button("Start Tour", type="primary", icon=":material/play_arrow:", width="stretch", key="dash_start_tour"):
                    _start_tour()
                    st.rerun()
            with wc3:
                if st.button("Dismiss", width="stretch", key="dash_dismiss_tour"):
                    auth.set_onboarding_completed(user.user_id, True)
                    st.session_state.tour_prompt_dismissed = True
                    st.rerun()

    with _tour_spotlight_container("Dashboard", "Dashboard Overview"):
        qc, bc = st.columns([4.8, 1.2], vertical_alignment="center")
        with qc:
            q_txt = st.text_input("Quick ask", placeholder="Ask anything about your uploaded documents…", label_visibility="collapsed", key="dash_q")
        with bc:
            if st.button("Ask AI", type="primary", icon=":material/arrow_forward:", width="stretch", key="dash_ask_btn"):
                if q_txt.strip():
                    st.session_state.pending_question = q_txt.strip()
                    st.session_state.nav_page = "Chat Workspace"
                    st.rerun()

        st.markdown('<div style="height:0.55rem;"></div>', unsafe_allow_html=True)
        db_state = "Ready" if stats["vector_db_ready"] else "Empty"
        cards = [
            metric_card_html("Total Documents", str(stats["indexed_documents"]), f"{stats['total_documents']} registered", "file"),
            metric_card_html("Indexed Chunks", str(stats["total_chunks"]), f"Size {stats['chunk_size']} / {stats['chunk_overlap']}", "layers"),
            metric_card_html("Embedding Model", stats["embedding_model"], f"Dim: {stats['vector_db_dimension'] or '—'} · shared", "cpu"),
            metric_card_html("LLM Service", llm_label, stats["ollama_model"], "activity"),
            metric_card_html("Vector Database", db_state, "Supabase pgvector · RLS" if USE_PGVECTOR else "Isolated per user", "database"),
        ]
        st.markdown(f'<div class="metric-grid">{"".join(cards)}</div>', unsafe_allow_html=True)

    st.markdown(f'<div class="section-title">{icon("layers", "currentColor", 15)}<span>Quick Actions</span></div>', unsafe_allow_html=True)
    qa = st.columns(4)
    qa[0].button("New Chat", icon=":material/add_comment:", type="primary", width="stretch", on_click=_new_chat, args=(auth, user.user_id))
    qa[1].button("Upload Documents", icon=":material/upload_file:", width="stretch", on_click=_navigate_to, args=("Documents",))
    qa[2].button("Open Evaluation", icon=":material/bar_chart:", width="stretch", on_click=_navigate_to, args=("Evaluation",))
    qa[3].button("Settings", icon=":material/settings:", width="stretch", on_click=_navigate_to, args=("Settings",))

    st.markdown('<div style="height:0.55rem;"></div>', unsafe_allow_html=True)
    lc, rc = st.columns([1.45, 1.0])
    with lc:
        st.markdown(f'<div class="section-title">{icon("file", "currentColor", 15)}<span>Recent Documents</span></div>', unsafe_allow_html=True)
        if not docs_cache:
            render_empty_state("file", "No documents yet", "No documents yet. Upload your first PDF or TXT file to get started.", min_height="190px")
            if st.button("Upload Your First Document", type="primary", icon=":material/upload_file:", key="dash_empty_up"):
                st.session_state.nav_page = "Documents"
                st.rerun()
        else:
            rows = "".join(
                f'<tr><td style="font-weight:500;">{esc(d.get("filename"))}</td>'
                f'<td><span class="badge badge-neutral">{esc(str(d.get("file_type", "")).upper())}</span></td>'
                f'<td class="mono">{esc(d.get("file_size_display", "—"))}</td>'
                f'<td class="mono">{esc(d.get("num_chunks", 0))}</td>'
                f'<td>{status_badge(d.get("status", "Unknown"))}</td></tr>'
                for d in docs_cache[:5]
            )
            st.markdown(
                f'<div class="saas-table-wrap"><table class="saas-table">'
                f'<thead><tr><th>Document</th><th>Type</th><th>Size</th><th>Chunks</th><th>Status</th></tr></thead>'
                f'<tbody>{rows}</tbody></table></div>',
                unsafe_allow_html=True,
            )

    with rc:
        st.markdown(f'<div class="section-title">{icon("shield", "currentColor", 15)}<span>Service Health</span></div>', unsafe_allow_html=True)
        emb_s = "Loaded" if pipeline.embedding_model.is_loaded else "Standby"
        st.markdown(
            f'<div class="glass-card">'
            f'<div class="kv-row"><span class="kv-key">Vector Database</span><span class="kv-val">{status_badge(db_state)}</span></div>'
            f'<div class="kv-row"><span class="kv-key">LLM Service</span><span class="kv-val">{status_badge(llm_label, llm_kind)}</span></div>'
            f'<div class="kv-row"><span class="kv-key">Embeddings</span><span class="kv-val">{status_badge(emb_s, "gold" if pipeline.embedding_model.is_loaded else "neutral")}</span></div>'
            f'<div class="kv-row"><span class="kv-key">LLM Provider</span><span class="kv-val">{"Gemini (Free Tier)" if stats.get("llm_provider") == "gemini" else "Ollama (Local)"}</span></div>'
            f'<div class="kv-row"><span class="kv-key">Active Model</span><span class="kv-val mono">{esc(stats.get("llm_model", stats["ollama_model"]))}</span></div>'
            f'</div>',
            unsafe_allow_html=True,
        )
        if st.button("Verify Service Status", icon=":material/health_and_safety:", width="stretch", key="dash_chk_srv"):
            loader = st.empty()
            with loader.container():
                render_gold_loader("Checking inference service...")
            st.session_state.ollama_status = pipeline.check_llm_status()
            loader.empty()
            st.rerun()

    st.markdown(f'<div class="section-title">{icon("chat", "currentColor", 15)}<span>Recent Chat Activity</span></div>', unsafe_allow_html=True)
    user_msgs = [m for m in st.session_state.messages if m["role"] == "user"]
    if not user_msgs:
        render_empty_state("chat", "No conversations yet", "Your NexaDocs assistant is ready. Upload a document to begin asking questions.")
    else:
        items = "".join(
            f'<div class="doc-card" style="padding:0.76rem 1rem;margin-bottom:0.48rem;display:flex;justify-content:space-between;align-items:center;gap:1rem;">'
            f'<span style="font-size:0.86rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{esc(m["content"])}</span>'
            f'<span class="badge badge-gold">#{i + 1}</span></div>'
            for i, m in enumerate(reversed(user_msgs[-4:]))
        )
        st.markdown(items, unsafe_allow_html=True)


# ---------------------------------------------------------------------------
# PAGE 2: CHAT WORKSPACE (Persisted Per-User Chat History)
# ---------------------------------------------------------------------------
def _stream_chat_turn(question: str) -> None:
    auth.append_chat_message(user.user_id, "user", question)
    st.session_state.messages.append({"role": "user", "content": question, "sources": [], "retrieved_chunks": []})
    st.markdown(
        f'<div class="chat-row chat-row-user"><div class="chat-bubble-user">'
        f'<div class="chat-meta-user"><span>You</span>{icon("user", "currentColor")}</div>'
        f'<div>{esc(question)}</div></div></div>',
        unsafe_allow_html=True,
    )

    lc, _ = st.columns([0.92, 0.08])
    with lc:
        st.markdown(f'<div class="chat-ai-header"><span class="ai-avatar">{icon("logo", "#101010", 13)}</span><span class="ai-name">NexaDocs AI</span></div>', unsafe_allow_html=True)
        loader = st.empty()
        with loader.container():
            render_gold_loader("Searching relevant information...")
        try:
            active_filter = st.session_state.get("chat_filter_doc_ids") or None
            retrieved, sources, notice = pipeline.retrieve_context(question, filter_document_ids=active_filter)
        except Exception as exc:
            loader.empty()
            render_error_state("Retrieval error", "Could not search your vector database.", traceback.format_exc())
            auth.append_chat_message(user.user_id, "assistant", f"Retrieval error: {exc}", llm_error=str(exc))
            st.session_state.messages.append({"role": "assistant", "content": f"Retrieval error: {exc}", "sources": [], "retrieved_chunks": []})
            return
        loader.empty()

        if notice:
            auth.append_chat_message(user.user_id, "assistant", notice, llm_error=notice)
            st.session_state.messages.append({"role": "assistant", "content": notice, "sources": [], "retrieved_chunks": []})
            st.info(notice)
            return

        chunk_dicts = [c.to_dict() for c in retrieved]
        msg_id = auth.append_chat_message(user.user_id, "assistant", "", sources=sources, retrieved_chunks=chunk_dicts)
        st.session_state.messages.append({"id": msg_id, "role": "assistant", "content": "", "sources": sources, "retrieved_chunks": chunk_dicts})
        idx = len(st.session_state.messages) - 1

        from src.llm.gemini_client import GeminiError
        from src.llm.ollama_client import OllamaError

        gen_loader = st.empty()
        with gen_loader.container():
            render_gold_loader("Generating your answer...")
        box = st.container(border=True)
        placeholder = box.empty()
        full = ""
        try:
            first_token = True
            for token in pipeline.stream_answer(question, retrieved):
                if first_token:
                    gen_loader.empty()
                    first_token = False
                full += token
                st.session_state.messages[idx]["content"] = full
                placeholder.markdown(full + " ▍")
            gen_loader.empty()
            full = full.strip() or "No response text was returned."
            st.session_state.messages[idx]["content"] = full
            auth.update_chat_message_content(msg_id, user.user_id, full)
            placeholder.markdown(full)
        except (OllamaError, GeminiError) as exc:
            gen_loader.empty()
            msg = str(exc) if isinstance(exc, GeminiError) else "The language model service is currently unavailable. Retrieved source chunks are shown below for direct inspection."
            st.session_state.messages[idx]["content"] = msg
            auth.update_chat_message_content(msg_id, user.user_id, msg, llm_error=str(exc))
            placeholder.empty()
            render_error_state("Language model service unavailable", msg, str(exc))
        except Exception as exc:
            gen_loader.empty()
            msg = "An unexpected error occurred while generating the answer."
            st.session_state.messages[idx]["content"] = msg
            auth.update_chat_message_content(msg_id, user.user_id, msg, llm_error=str(exc))
            placeholder.empty()
            render_error_state("Generation error", "Please retry your question.", traceback.format_exc())

        render_sources_and_context(sources, chunk_dicts)


def render_chat_page() -> None:
    render_page_hero("chat", "Chat Workspace", "Ask questions about your uploaded documents.", help_text="NexaDocs retrieves relevant chunks and answers strictly from your documents.")
    cn, c_new, c_clr = st.columns([4.2, 1.0, 0.9], vertical_alignment="center")
    with cn:
        if not stats["vector_db_ready"]:
            st.info("Your NexaDocs assistant is ready. Upload a document to begin asking questions.")
    with c_new:
        st.button("New Chat", icon=":material/add_comment:", width="stretch", key="cw_new", on_click=_new_chat, args=(auth, user.user_id))
    with c_clr:
        if st.button("Clear", icon=":material/delete_sweep:", width="stretch", key="cw_clr", disabled=not st.session_state.messages):
            auth.clear_chat_history(user.user_id)
            st.session_state.messages = []
            st.toast("Conversation cleared.")
            st.rerun()

    ready_docs_for_filter = [d for d in docs_cache if d.get("status") == "Successfully indexed" and d.get("doc_id")]
    if ready_docs_for_filter:
        with st.expander("Filter documents (optional)", expanded=False):
            id_to_label = {str(d["doc_id"]): f'{d.get("filename", "Document")} ({str(d["doc_id"])[:8]})' for d in ready_docs_for_filter}
            valid_prev = [did for did in (st.session_state.get("chat_filter_doc_ids") or []) if did in id_to_label]
            chosen_ids = st.multiselect(
                "Restrict search to selected documents (leave empty to search all)",
                options=list(id_to_label.keys()),
                default=valid_prev,
                format_func=lambda did: id_to_label.get(did, did),
                key="cw_doc_filter_ms",
            )
            st.session_state.chat_filter_doc_ids = list(chosen_ids)
    else:
        st.session_state.chat_filter_doc_ids = []

    pending = st.session_state.pending_question
    if pending:
        st.session_state.pending_question = None

    with _tour_spotlight_container("Chat Workspace", "Chat Interface"):
        if not st.session_state.messages and not pending:
            render_empty_state("chat", "Your NexaDocs assistant is ready", "Upload a document to begin asking questions and receiving source-cited answers.", min_height="185px")
            if not stats["vector_db_ready"]:
                if st.button("Go to Documents", type="primary", icon=":material/upload_file:", key="cw_empty_docs"):
                    st.session_state.nav_page = "Documents"
                    st.rerun()
            else:
                st.markdown('<div class="section-label">Suggested Prompts</div>', unsafe_allow_html=True)
                starters = [
                    "What are the main objectives mentioned in my document?",
                    "What are the three main types of machine learning?",
                    "How does backpropagation train a neural network?",
                    "What are the two main phases of a RAG system?",
                ]
                cols = st.columns(2)
                for i, q in enumerate(starters):
                    if cols[i % 2].button(q, key=f"sq_{i}", width="stretch"):
                        st.session_state.pending_question = q
                        st.rerun()
        else:
            for m in st.session_state.messages:
                if m["role"] == "user":
                    st.markdown(
                        f'<div class="chat-row chat-row-user"><div class="chat-bubble-user">'
                        f'<div class="chat-meta-user"><span>You</span>{icon("user", "currentColor")}</div>'
                        f'<div>{esc(m["content"])}</div></div></div>',
                        unsafe_allow_html=True,
                    )
                else:
                    lc, _ = st.columns([0.92, 0.08])
                    with lc:
                        st.markdown(f'<div class="chat-ai-header"><span class="ai-avatar">{icon("logo", "#101010", 13)}</span><span class="ai-name">NexaDocs AI</span></div>', unsafe_allow_html=True)
                        with st.container(border=True):
                            st.markdown(m["content"])
                        render_sources_and_context(m.get("sources", []), m.get("retrieved_chunks", []))

    if pending:
        _stream_chat_turn(pending)
        st.rerun()

    prompt = st.chat_input("Ask a question about your documents… (Shift+Enter for new line)")
    if prompt:
        _stream_chat_turn(prompt)
        st.rerun()


# ---------------------------------------------------------------------------
# PAGE 3: DOCUMENTS (Unobstructed Drag-and-Drop + 3D Digital Document Vault)
# ---------------------------------------------------------------------------
def _map_backend_stage(stage: str) -> str:
    low = (stage or "").lower()
    if "validat" in low:
        return "Validating"
    if "saving" in low or "uploading" in low:
        return "Uploading"
    if "extract" in low or "chunk" in low or "cleaning" in low:
        return "Extracting content"
    if "embedding" in low:
        return "Generating embeddings"
    if "storing" in low or "faiss" in low or "indexing" in low or "pgvector" in low:
        return "Indexing"
    if "complete" in low:
        return "Ready"
    return stage or "File selected"


def _render_vault_stage(files_info: list[tuple[str, str, str]], active_stage: str | None = None) -> str:
    """Render the layered 3D Digital Document Vault transfer visual (zero bucket icon)."""
    transferring = active_stage is not None
    queue_cards = []
    for i, (fname, ext, sz) in enumerate(files_info[:6]):
        cls = "vault-file-card transferring" if transferring else "vault-file-card"
        delay = f'style="animation-delay:{i * 0.16:.2f}s;"' if transferring else ""
        badge = status_badge(active_stage if transferring else "File selected", "gold" if transferring else "neutral")
        queue_cards.append(
            f'<div class="{cls}" {delay}>'
            f'<div style="display:flex;align-items:center;gap:0.45rem;min-width:0;">'
            f'{icon("file", "#C6A15B", 14)}'
            f'<span style="font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{esc(fname)}</span>'
            f'<span class="badge badge-neutral">{esc(ext)}</span></div>'
            f'<div style="display:flex;align-items:center;gap:0.45rem;flex-shrink:0;">'
            f'<span class="mono" style="font-size:0.72rem;color:var(--text-secondary);">{esc(sz)}</span>'
            f'{badge}</div></div>'
        )
    if not queue_cards:
        queue_cards.append('<div class="vault-file-card" style="opacity:0.72;justify-content:center;color:var(--text-secondary);">Selected files appear here ready for transfer</div>')
    trail_cls = "vault-trail active" if transferring else "vault-trail"
    hub_cls = "vault-hub-icon active" if transferring else "vault-hub-icon"
    hub_sub = active_stage if transferring else f"{len(files_info)} file(s) staged" if files_info else "Ready to receive PDF / TXT"
    return (
        '<div class="vault-stage">'
        f'<div class="vault-queue">{"".join(queue_cards)}</div>'
        f'<div><div class="{trail_cls}"></div></div>'
        f'<div class="vault-hub"><div class="{hub_cls}">{_ICONS["vault"]}</div>'
        '<div class="vault-hub-title">Digital Document Vault</div>'
        f'<div class="vault-hub-sub">{esc(hub_sub)}</div></div>'
        '</div>'
    )


def _upload_key(uf: Any) -> str:
    fid = getattr(uf, "file_id", None)
    return str(fid) if fid else f"{uf.name}:{getattr(uf, 'size', 0)}"


def render_documents_page() -> None:
    render_page_hero("upload", "Documents", "Drag and drop PDF or TXT files directly into the upload area, or click to browse.", help_text="Files are validated, extracted, embedded, and indexed into your private NexaDocs vault.")
    if cloud_store is not None:
        if USE_PGVECTOR:
            st.caption(
                f"Persistent cloud RAG active (`{cloud_store.bucket}` + Supabase `pgvector` · scoped to your user UUID via RLS)."
            )
        else:
            st.caption(
                f"Persistent cloud storage active (`{cloud_store.bucket}` · scoped to your user UUID). "
                "Semantic FAISS vector indexes remain local to this host and are not synced across different computers."
            )

    with st.expander("Chunking Preferences", expanded=False):
        c1, c2 = st.columns(2)
        with c1:
            chunk_size = st.number_input("Chunk Size (characters)", 200, 2000, int(user.pref_chunk_size), 50)
        with c2:
            max_ov = max(0, int(chunk_size) - 50)
            chunk_overlap = st.number_input("Chunk Overlap (characters)", 0, max_ov, min(int(user.pref_chunk_overlap), max_ov), 10)
    if "chunk_size" not in locals():
        chunk_size = int(user.pref_chunk_size)
        chunk_overlap = int(user.pref_chunk_overlap)

    with _tour_spotlight_container("Documents", "Document Upload Area"):
        st.markdown(
            '<div style="font-size:0.84rem;color:var(--text-secondary);margin-bottom:0.45rem;">'
            '<strong>Drop zone:</strong> Drag PDF or TXT files anywhere inside the dashed frame below, or click <strong>Upload</strong> to browse your device.</div>',
            unsafe_allow_html=True,
        )
        # Primary unobstructed native Streamlit drag-and-drop uploader (ZERO overlapping overlays!)
        uploaded_raw = st.file_uploader(
            "Drag and drop PDF or TXT files here, or click to browse",
            type=["pdf", "txt"],
            accept_multiple_files=True,
            label_visibility="collapsed",
            key="nexadocs_file_uploader",
        )

    active_files = [f for f in (uploaded_raw or []) if _upload_key(f) not in st.session_state.removed_upload_ids]
    files_meta = [(f.name, Path(f.name).suffix.upper().lstrip("."), format_file_size(len(f.getvalue()))) for f in active_files]

    vault_box = st.empty()
    vault_box.markdown(_render_vault_stage(files_meta, active_stage=None), unsafe_allow_html=True)

    if active_files:
        st.markdown('<div style="height:0.55rem;"></div>', unsafe_allow_html=True)
        for uf in active_files:
            ukey = _upload_key(uf)
            ext = Path(uf.name).suffix.upper().lstrip(".")
            sz = format_file_size(len(uf.getvalue()))
            fc, rc = st.columns([4.8, 0.9], vertical_alignment="center")
            with fc:
                st.markdown(
                    f'<div class="doc-card" style="padding:0.65rem 0.95rem;margin:0;display:flex;justify-content:space-between;align-items:center;gap:0.8rem;">'
                    f'<div style="display:flex;align-items:center;gap:0.55rem;min-width:0;">'
                    f'{icon("file", "#C6A15B", 15)}'
                    f'<span style="font-weight:600;font-size:0.86rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">{esc(uf.name)}</span>'
                    f'<span class="badge badge-neutral">{esc(ext)}</span></div>'
                    f'<div style="display:flex;align-items:center;gap:0.55rem;">'
                    f'<span class="mono" style="font-size:0.75rem;color:var(--text-secondary);">{esc(sz)}</span>'
                    f'{status_badge("File selected", "neutral")}</div></div>',
                    unsafe_allow_html=True,
                )
            with rc:
                if st.button("Remove", key=f"rm_sel_{ukey}", width="stretch"):
                    st.session_state.removed_upload_ids.add(ukey)
                    st.rerun()
            st.markdown('<div style="height:0.32rem;"></div>', unsafe_allow_html=True)

        if st.button("Process & Index Documents", type="primary", icon=":material/upload:", key="up_process_btn"):
            any_ok = False
            for idx, uf in enumerate(active_files):
                cur_meta = [(uf.name, Path(uf.name).suffix.upper().lstrip("."), format_file_size(len(uf.getvalue())))]
                with st.status(f"[{idx + 1}/{len(active_files)}] Transferring to vault: {uf.name}", expanded=True) as s_ui:
                    loader_box = st.empty()
                    pb = st.progress(0.0)
                    stage_log: list[str] = []

                    def on_stage(stage: str, pct: float, _pb=pb, _lb=loader_box, _log=stage_log, _cm=cur_meta) -> None:
                        label = _map_backend_stage(stage)
                        _pb.progress(min(max(pct, 0.0), 1.0), text=label)
                        vault_box.markdown(_render_vault_stage(_cm, active_stage=label), unsafe_allow_html=True)
                        with _lb.container():
                            render_gold_loader(f"{label}...")
                        if not _log or _log[-1] != label:
                            _log.append(label)

                    try:
                        raw_bytes = uf.getvalue()
                        cloud_rec = None
                        if cloud_store is not None:
                            on_stage("Uploading to cloud storage...", 0.12)
                            c_res = cloud_store.upload_document(user.user_id, uf.name, raw_bytes, status="processing")
                            if c_res.duplicate:
                                loader_box.empty()
                                pb.empty()
                                s_ui.update(label=f"Duplicate skipped: {uf.name}", state="complete", expanded=False)
                                st.warning(c_res.message)
                                continue
                            if not c_res.success or not c_res.record:
                                loader_box.empty()
                                pb.empty()
                                s_ui.update(label=f"Cloud upload failed: {uf.name}", state="error", expanded=True)
                                st.error(c_res.message)
                                continue
                            cloud_rec = c_res.record
                            _refresh_cloud_docs()

                        if USE_PGVECTOR and cloud_rec is not None:
                            res = pipeline.ingest_document_to_pgvector(
                                document_id=cloud_rec["id"],
                                filename=uf.name,
                                file_bytes=raw_bytes,
                                chunk_size=int(chunk_size),
                                chunk_overlap=int(chunk_overlap),
                                progress_callback=on_stage,
                            )
                            _refresh_cloud_docs()
                        else:
                            res = pipeline.ingest_bytes(uf.name, raw_bytes, int(chunk_size), int(chunk_overlap), on_stage)
                            if cloud_store is not None and cloud_rec is not None:
                                if res.success:
                                    cloud_store.update_document_status(user.user_id, cloud_rec["id"], "ready")
                                elif res.status == "Duplicate":
                                    cloud_store.update_document_status(user.user_id, cloud_rec["id"], "duplicate")
                                else:
                                    cloud_store.update_document_status(user.user_id, cloud_rec["id"], "uploaded")
                                _refresh_cloud_docs()
                    except Exception as exc:
                        loader_box.empty()
                        pb.empty()
                        vault_box.markdown(_render_vault_stage(cur_meta, active_stage=None), unsafe_allow_html=True)
                        s_ui.update(label=f"Failed: {uf.name}", state="error", expanded=True)
                        render_error_state(f"Failed to process {uf.name}", str(exc), traceback.format_exc())
                        continue

                    loader_box.empty()
                    if res.success:
                        any_ok = True
                        st.markdown(f"**Stages:** {' → '.join(stage_log)}")
                        s_ui.update(label=f"Ready: {uf.name} ({res.num_chunks} chunks · {res.num_pages} page(s))", state="complete", expanded=False)
                    elif res.status == "Duplicate":
                        pb.empty()
                        s_ui.update(label=f"Duplicate skipped: {uf.name}", state="complete", expanded=False)
                        st.warning(res.message)
                    elif cloud_rec is not None:
                        pb.empty()
                        s_ui.update(label=f"Saved to cloud (indexing failed): {uf.name}", state="error", expanded=True)
                        st.warning(f"File is stored safely in Supabase (`{cloud_rec['storage_path']}`), but vector indexing failed: {res.message}")
                    else:
                        pb.empty()
                        s_ui.update(label=f"Failed: {uf.name}", state="error", expanded=True)
                        st.error(res.message)
            vault_box.markdown(_render_vault_stage(files_meta, active_stage=None), unsafe_allow_html=True)
            if any_ok:
                st.session_state.removed_upload_ids = set()
                _invalidate_user_caches()
                st.toast("Documents processed and ready in your Digital Document Vault.")

    sample_files = sorted(settings.sample_data_dir.glob("*.txt"))
    if sample_files:
        st.markdown('<div style="height:0.65rem;"></div>', unsafe_allow_html=True)
        with st.container(border=True):
            c1, c2 = st.columns([3.8, 1.4], vertical_alignment="center")
            with c1:
                st.markdown(f'<div class="section-title" style="margin:0;">{icon("file", "currentColor", 15)}<span>Starter AI/ML Sample Corpus ({len(sample_files)} files)</span></div>', unsafe_allow_html=True)
                st.caption("Load starter reference documents into your private vault to try Q&A and Evaluation.")
            with c2:
                if st.button("Add Sample Corpus", icon=":material/playlist_add:", width="stretch", key="up_sample_btn"):
                    ok_n = skip_n = fail_n = 0
                    with st.status("Indexing starter sample corpus…", expanded=True) as s_ui:
                        lb = st.empty()
                        pb = st.progress(0.0)
                        for i, p in enumerate(sample_files):
                            with lb.container():
                                render_gold_loader(f"Extracting content: {p.name}...")
                            pb.progress(i / len(sample_files), text=f"Indexing {p.name}")
                            if USE_PGVECTOR and cloud_store is not None:
                                p_bytes = p.read_bytes()
                                c_res = cloud_store.upload_document(user.user_id, p.name, p_bytes, status="processing")
                                if c_res.duplicate:
                                    skip_n += 1
                                    continue
                                if not c_res.success or not c_res.record:
                                    fail_n += 1
                                    continue
                                r = pipeline.ingest_document_to_pgvector(
                                    c_res.record["id"], p.name, p_bytes, int(chunk_size), int(chunk_overlap)
                                )
                            else:
                                r = pipeline.ingest_file(p, int(chunk_size), int(chunk_overlap))
                            ok_n += int(r.success)
                            skip_n += int(r.status == "Duplicate")
                            fail_n += int(not r.success and r.status != "Duplicate")
                        lb.empty()
                        pb.progress(1.0, text="Ready")
                        s_ui.update(label=f"Ready: {ok_n} indexed · {skip_n} duplicates · {fail_n} failed", state="complete", expanded=False)
                    if ok_n:
                        _invalidate_user_caches()
                        _refresh_cloud_docs()
                        st.toast(f"Added {ok_n} sample document(s) to your vault.")

    if cloud_store is not None:
        cloud_docs, cloud_err = _load_cloud_docs()
        ch_l, ch_r = st.columns([4.0, 1.0], vertical_alignment="center")
        with ch_l:
            st.markdown(f'<div class="section-title" style="margin-top:1.1rem;">{icon("database", "currentColor", 15)}<span>Your Cloud Documents ({len(cloud_docs)})</span></div>', unsafe_allow_html=True)
        with ch_r:
            if st.button("Refresh", icon=":material/refresh:", width="stretch", key="cloud_docs_ref"):
                _refresh_cloud_docs()
                st.rerun()

        if cloud_err:
            render_error_state("Could not load cloud documents", cloud_err)
        elif not cloud_docs:
            render_empty_state("file", "No cloud documents yet", "No documents yet. Upload your first PDF or TXT file to store it securely in Supabase.")
        else:
            local_by_name = (
                {}
                if USE_PGVECTOR
                else {str(d.get("filename", "")).lower(): d for d in _cached_user_docs(user.user_id, st.session_state.kb_version, cfg_key)}
            )
            cgrid = st.columns(2)
            for i, cdoc in enumerate(cloud_docs):
                cid = cdoc["id"]
                with cgrid[i % 2]:
                    with st.container(border=True):
                        if USE_PGVECTOR:
                            is_indexed = cdoc.get("status") == "ready"
                            local_badge = (
                                status_badge(f"pgvector · {cdoc.get('num_chunks', 0)} chunks", "gold")
                                if is_indexed
                                else status_badge("Not indexed", "neutral")
                            )
                        else:
                            in_local = cdoc["file_name"].lower() in local_by_name
                            local_badge = status_badge("Indexed locally", "gold") if in_local else status_badge("Cloud only", "neutral")
                        st.markdown(
                            f'<div style="display:flex;justify-content:space-between;gap:0.5rem;">'
                            f'<div style="font-weight:650;font-size:0.9rem;word-break:break-word;">{esc(cdoc["file_name"])}</div>'
                            f'<span class="mono" style="font-size:0.75rem;color:var(--text-secondary);white-space:nowrap;">{esc(cdoc["file_size_display"])}</span></div>'
                            f'<div style="display:flex;flex-wrap:wrap;gap:0.35rem;margin:0.38rem 0 0.45rem 0;">'
                            f'<span class="badge badge-neutral">{esc(cdoc["file_type"].upper())}</span>'
                            f'{status_badge(cdoc["status"])}{local_badge}</div>'
                            f'<div class="mono" style="font-size:0.7rem;color:var(--text-muted);word-break:break-all;margin-bottom:0.55rem;">{esc(cdoc["storage_path"])}</div>',
                            unsafe_allow_html=True,
                        )
                        a1, a2, a3 = st.columns(3)
                        with a1:
                            if cid in st.session_state.cloud_download_payload:
                                dl_bytes, dl_name = st.session_state.cloud_download_payload[cid]
                                st.download_button("Save File", dl_bytes, file_name=dl_name, key=f"cdl_save_{cid}", width="stretch")
                            elif st.button("Download", key=f"cdl_{cid}", width="stretch"):
                                ok_d, msg_d, data_d, name_d = cloud_store.download_document(user.user_id, cid)
                                if ok_d and data_d is not None and name_d:
                                    st.session_state.cloud_download_payload[cid] = (data_d, name_d)
                                    st.rerun()
                                else:
                                    st.error(msg_d)
                        with a2:
                            btn_lbl = ("Re-index" if cdoc.get("status") == "ready" else "Index") if USE_PGVECTOR else ("Index Here" if cdoc["file_name"].lower() not in local_by_name else "Re-index")
                            if st.button(btn_lbl, key=f"cidx_{cid}", width="stretch"):
                                ok_d, msg_d, data_d, name_d = cloud_store.download_document(user.user_id, cid)
                                if not ok_d or data_d is None or not name_d:
                                    st.error(msg_d)
                                elif USE_PGVECTOR:
                                    r_pg = pipeline.ingest_document_to_pgvector(
                                        cid, name_d, data_d, int(chunk_size), int(chunk_overlap), is_reindex=True
                                    )
                                    if r_pg.success:
                                        _invalidate_user_caches()
                                        _refresh_cloud_docs()
                                        st.toast(r_pg.message)
                                        st.rerun()
                                    else:
                                        st.error(r_pg.message)
                                else:
                                    old_loc = local_by_name.get(name_d.lower())
                                    if old_loc:
                                        pipeline.remove_document(old_loc["doc_id"])
                                    r_loc = pipeline.ingest_bytes(name_d, data_d, int(chunk_size), int(chunk_overlap))
                                    if r_loc.success:
                                        cloud_store.update_document_status(user.user_id, cid, "ready")
                                        _invalidate_user_caches()
                                        _refresh_cloud_docs()
                                        st.toast(f"Indexed '{name_d}' into local FAISS.")
                                        st.rerun()
                                    else:
                                        st.error(r_loc.message)
                        with a3:
                            if st.session_state.confirm_cloud_del_id == cid:
                                if st.button("Confirm", key=f"cdely_{cid}", type="primary", width="stretch"):
                                    ok_del, msg_del, _ = cloud_store.delete_document(user.user_id, cid)
                                    st.session_state.confirm_cloud_del_id = None
                                    if ok_del:
                                        if not USE_PGVECTOR:
                                            old_loc = local_by_name.get(cdoc["file_name"].lower())
                                            if old_loc:
                                                pipeline.remove_document(old_loc["doc_id"])
                                        _invalidate_user_caches()
                                        _refresh_cloud_docs()
                                        st.toast(msg_del)
                                        st.rerun()
                                    else:
                                        st.error(msg_del)
                            elif st.button("Delete", key=f"cdel_{cid}", width="stretch"):
                                st.session_state.confirm_cloud_del_id = cid
                                st.rerun()
                        if st.session_state.confirm_cloud_del_id == cid:
                            if st.button("Cancel Delete", key=f"cdeln_{cid}", width="stretch"):
                                st.session_state.confirm_cloud_del_id = None
                                st.rerun()
                        with st.expander("Replace file safely"):
                            rep_file = st.file_uploader("Upload replacement PDF/TXT", type=["pdf", "txt"], accept_multiple_files=False, key=f"crep_{cid}")
                            if rep_file is not None and st.button("Replace Document", key=f"crep_btn_{cid}", type="primary", width="stretch"):
                                rep_bytes = rep_file.getvalue()
                                rep_res = cloud_store.upload_document(user.user_id, rep_file.name, rep_bytes, status="processing" if USE_PGVECTOR else "uploaded", replace_doc_id=cid)
                                if rep_res.success:
                                    if USE_PGVECTOR:
                                        r_rep = pipeline.ingest_document_to_pgvector(
                                            cid, rep_file.name, rep_bytes, int(chunk_size), int(chunk_overlap), is_reindex=True
                                        )
                                        if not r_rep.success:
                                            st.warning(f"File replaced, but re-indexing failed: {r_rep.message}")
                                    else:
                                        old_loc = local_by_name.get(cdoc["file_name"].lower())
                                        if old_loc:
                                            pipeline.remove_document(old_loc["doc_id"])
                                    _invalidate_user_caches()
                                    _refresh_cloud_docs()
                                    st.toast(rep_res.message)
                                    st.rerun()
                                else:
                                    st.error(rep_res.message)

    if not USE_PGVECTOR:
        docs = _cached_user_docs(user.user_id, st.session_state.kb_version, cfg_key)
        local_heading = "Local Indexed Documents (FAISS)" if cloud_store is not None else "Your Uploaded Documents"
        st.markdown(f'<div class="section-title" style="margin-top:1.1rem;">{icon("file", "currentColor", 15)}<span>{local_heading} ({len(docs)})</span></div>', unsafe_allow_html=True)
        if not docs:
            render_empty_state("file", "No documents yet", "No documents yet. Upload your first PDF or TXT file to get started.")
        else:
            grid = st.columns(2)
            for i, doc in enumerate(docs):
                with grid[i % 2]:
                    with st.container(border=True):
                        st.markdown(
                            f'<div style="display:flex;justify-content:space-between;gap:0.5rem;">'
                            f'<div style="font-weight:650;font-size:0.9rem;word-break:break-word;">{esc(doc.get("filename"))}</div>'
                            f'<span class="mono" style="font-size:0.75rem;color:var(--text-secondary);white-space:nowrap;">{esc(doc.get("file_size_display", "—"))}</span></div>'
                            f'<div style="display:flex;flex-wrap:wrap;gap:0.35rem;margin:0.38rem 0 0.55rem 0;">'
                            f'<span class="badge badge-neutral">{esc(str(doc.get("file_type", "")).upper())}</span>{status_badge(doc.get("status", "Unknown"))}</div>'
                            f'<div style="display:flex;flex-wrap:wrap;gap:0.9rem;font-size:0.77rem;color:var(--text-secondary);margin-bottom:0.55rem;">'
                            f'<span>Pages: <strong>{esc(doc.get("num_pages", 0))}</strong></span>'
                            f'<span>Chunks: <strong>{esc(doc.get("num_chunks", 0))}</strong></span>'
                            f'<span>{esc(doc.get("upload_date", "—"))}</span></div>',
                            unsafe_allow_html=True,
                        )
                        _delete_doc_with_confirm(doc["doc_id"], "confirm_upload_del_id", "up")


# ---------------------------------------------------------------------------
# PAGE 4: KNOWLEDGE BASE
# ---------------------------------------------------------------------------
@st.fragment
def _render_kb_explorer() -> None:
    docs = _get_active_docs()
    if not docs:
        render_empty_state("database", "Knowledge base empty", "Your knowledge base will appear here after your documents are processed.", min_height="200px")
        if st.button("Upload Documents", type="primary", icon=":material/upload_file:", key="kb_empty_up"):
            st.session_state.nav_page = "Documents"
            st.rerun(scope="app")
        return

    cs, ct, cst, cso, cr = st.columns([2.4, 0.9, 1.2, 1.1, 0.95], vertical_alignment="center")
    with cs:
        q = st.text_input("Search", placeholder="Search filename or ID…", label_visibility="collapsed", key="kb_q").strip().lower()
    with ct:
        ft = st.selectbox("Type", ["All", "PDF", "TXT"], label_visibility="collapsed", key="kb_type")
    with cst:
        fs = st.selectbox("Status", ["All"] + sorted({str(d.get("status", "Unknown")) for d in docs}), label_visibility="collapsed", key="kb_status")
    with cso:
        sb = st.selectbox("Sort", ["Newest", "Name (A–Z)", "Chunks ↓", "Size ↓", "Pages ↓"], label_visibility="collapsed", key="kb_sort")
    with cr:
        if st.button("Refresh", icon=":material/refresh:", width="stretch", key="kb_ref"):
            pipeline.refresh_from_disk()
            _invalidate_user_caches()
            st.toast("Knowledge base updated.")
            st.rerun(scope="app")

    filtered = [
        d for d in docs
        if (not q or q in str(d.get("filename", "")).lower() or q in str(d.get("doc_id", "")).lower())
        and (ft == "All" or str(d.get("file_type", "")).upper() == ft)
        and (fs == "All" or str(d.get("status", "Unknown")) == fs)
    ]
    if sb == "Name (A–Z)":
        filtered.sort(key=lambda d: str(d.get("filename", "")).lower())
    elif sb == "Chunks ↓":
        filtered.sort(key=lambda d: int(d.get("num_chunks", 0)), reverse=True)
    elif sb == "Size ↓":
        filtered.sort(key=lambda d: int(d.get("file_size_bytes", 0)), reverse=True)
    elif sb == "Pages ↓":
        filtered.sort(key=lambda d: int(d.get("num_pages", 0)), reverse=True)

    st.caption(f"Showing **{len(filtered)}** of **{len(docs)}** document(s).")
    if not filtered:
        render_empty_state("search", "No matching documents", "Try clearing your search or adjusting filters.")
        return

    rows = "".join(
        f'<tr><td style="font-weight:500;">{esc(d.get("filename"))}</td>'
        f'<td><span class="badge badge-neutral">{esc(str(d.get("file_type", "")).upper())}</span></td>'
        f'<td class="mono">{esc(d.get("file_size_display", "—"))}</td>'
        f'<td class="mono">{esc(d.get("num_pages", 0))}</td>'
        f'<td class="mono">{esc(d.get("num_chunks", 0))}</td>'
        f'<td>{status_badge(d.get("status", "Unknown"))}</td>'
        f'<td class="mono" style="color:var(--text-secondary);font-size:0.76rem;">{esc(d.get("upload_date", "—"))}</td></tr>'
        for d in filtered
    )
    st.markdown(
        f'<div class="saas-table-wrap"><table class="saas-table">'
        f'<thead><tr><th>Document</th><th>Type</th><th>Size</th><th>Pages</th><th>Chunks</th><th>Status</th><th>Uploaded</th></tr></thead>'
        f'<tbody>{rows}</tbody></table></div>',
        unsafe_allow_html=True,
    )

    for doc in filtered:
        doc_id = doc["doc_id"]
        with st.expander(f"{doc['filename']}  ·  {doc.get('status')}  ·  {doc.get('num_chunks', 0)} chunks"):
            mc, ac = st.columns([3.8, 1.4], vertical_alignment="center")
            with mc:
                st.markdown(f"**Status:** {status_badge(doc.get('status', 'Unknown'))}", unsafe_allow_html=True)
                st.write(f"**Pages:** {doc.get('num_pages', 0)} · **Chunks:** {doc.get('num_chunks', 0)} · **Uploaded:** {doc.get('upload_date', '—')}")
                if doc.get("error_message"):
                    st.error(doc["error_message"])
            with ac:
                _delete_doc_with_confirm(doc_id, "confirm_delete_doc_id", "kb")
            chunks = pipeline.vector_store.get_chunks_by_doc_id(doc_id)
            if chunks:
                for ch in chunks[:3]:
                    st.markdown(f'**`{ch.chunk_id}`** · Page {ch.metadata.get("page_number", "—")}<div class="chunk-box">{esc(ch.text)}</div>', unsafe_allow_html=True)


def render_knowledge_base_page() -> None:
    render_page_hero("database", "Knowledge Base", "Explore the processed chunks and indexed content stored in your private workspace.", help_text="Search, inspect chunks, or remove documents cleanly from your vector store.")
    if cloud_store is not None:
        if USE_PGVECTOR:
            st.caption(
                f"Persistent chunks & 384-dim embeddings are stored in Supabase `pgvector` and linked to `{cloud_store.bucket}` via RLS."
            )
        else:
            st.caption(
                f"Note: Download, Replace, and cloud deletion for `{cloud_store.bucket}` are managed on the **Documents** page. "
                "The chunks shown below live in this host's local per-user FAISS index."
            )
    with _tour_spotlight_container("Knowledge Base", "Knowledge Base Explorer"):
        summary = [
            metric_card_html("Indexed Documents", str(stats["indexed_documents"]), f"{stats['total_documents']} registered", "file"),
            metric_card_html("Total Chunks", str(stats["total_chunks"]), f"Dim: {stats['vector_db_dimension'] or '—'}", "layers"),
            metric_card_html("Failed Documents", str(stats["failed_documents"]), "Healthy" if stats["failed_documents"] == 0 else "Review below", "shield"),
        ]
        st.markdown(f'<div class="metric-grid metric-grid-3">{"".join(summary)}</div>', unsafe_allow_html=True)
        _render_kb_explorer()


# ---------------------------------------------------------------------------
# PAGE 5: EVALUATION
# ---------------------------------------------------------------------------
def _apply_altair_luxury(chart, is_dark: bool):
    axis_fg = "#B8B6B0" if is_dark else "#686661"
    title_fg = "#FAFAF8" if is_dark else "#191919"
    grid_fg = "rgba(232,231,227,0.09)" if is_dark else "#E8E7E3"
    dom_fg = "rgba(232,231,227,0.18)" if is_dark else "#D4D2CC"
    return (
        chart.configure(background="transparent", padding={"left": 6, "right": 14, "top": 8, "bottom": 6})
        .configure_view(strokeWidth=0, fill="transparent")
        .configure_axis(domainColor=dom_fg, gridColor=grid_fg, tickColor=dom_fg, labelColor=axis_fg, titleColor=title_fg, labelFont="Inter, sans-serif", titleFont="Inter, sans-serif", labelFontSize=10.5, titleFontSize=11, titlePadding=8)
        .configure_axisX(labelAngle=0)
        .configure_legend(labelColor=title_fg, titleColor=axis_fg, orient="top", offset=6, padding=4)
        .configure_title(color=title_fg, font="Inter, sans-serif", fontSize=13, anchor="start", offset=10)
    )


def render_evaluation_page() -> None:
    import altair as alt
    import pandas as pd
    from src.evaluation.evaluator import RAGEvaluator
    from src.evaluation.test_dataset import DEFAULT_EVALUATION_QUESTIONS

    evaluator = RAGEvaluator(pipeline, results_path=pipeline.config.evaluation_results_file)
    render_page_hero("chart", "Evaluation", "Measure retrieval accuracy, keyword coverage, token F1, and answer grounding.", help_text="Run transparent benchmark checks against your indexed documents.")

    with _tour_spotlight_container("Evaluation", "Evaluation Panel"):
        if not stats["vector_db_ready"]:
            render_empty_state("chart", "Ready to evaluate", "Add documents and questions to begin evaluating your RAG system.", min_height="190px")
            if st.button("Upload Documents", type="primary", icon=":material/upload_file:", key="ev_empty_up"):
                st.session_state.nav_page = "Documents"
                st.rerun()
            return

        ct, cr = st.columns([1.4, 2.6], vertical_alignment="bottom")
        with ct:
            eval_top_k = st.number_input("Evaluation Top-K", 1, 10, int(user.pref_top_k), 1)
        with cr:
            run_clicked = st.button(f"Run Evaluation ({len(DEFAULT_EVALUATION_QUESTIONS)} Questions)", type="primary", icon=":material/play_arrow:", key="ev_run", width="stretch")

        if run_clicked:
            loader = st.empty()
            with loader.container():
                render_gold_loader("Running evaluation across your documents...")
            try:
                report = evaluator.evaluate_all(top_k=int(eval_top_k), save_results=True)
                auth.record_evaluation_run(user.user_id, int(eval_top_k), stats["ollama_model"], report["summary"])
                _cached_eval_report.clear()
                st.session_state.eval_history.insert(0, report)
                loader.empty()
                st.toast("Evaluation completed and saved.")
            except Exception as exc:
                loader.empty()
                render_error_state("Evaluation failed", "Could not complete evaluation.", traceback.format_exc())
                return
        else:
            ep = evaluator.results_path
            report = _cached_eval_report(user.user_id, str(ep), ep.stat().st_mtime if ep.exists() else 0.0)

        def _render_eval_history() -> None:
            runs = auth.list_evaluation_runs(user.user_id, limit=20)
            if not runs:
                return
            with st.expander(f"Saved Evaluation History ({len(runs)})", expanded=False):
                h_rows = []
                for run in runs:
                    summ = run.get("summary") or {}
                    hr = summ.get("retrieval_hit_rate")
                    kw = summ.get("avg_keyword_coverage")
                    f1 = summ.get("avg_token_f1")
                    gr = summ.get("avg_grounding_score")
                    h_rows.append(
                        f'<tr>'
                        f'<td class="mono">{esc(str(run.get("created_at", ""))[:19])}</td>'
                        f'<td class="mono">{esc(run.get("top_k", ""))}</td>'
                        f'<td>{esc(run.get("model_name", "—"))}</td>'
                        f'<td class="mono">{"—" if hr is None else f"{float(hr) * 100:.1f}%"}</td>'
                        f'<td class="mono">{"—" if kw is None else f"{float(kw) * 100:.1f}%"}</td>'
                        f'<td class="mono">{"—" if f1 is None else f"{float(f1):.3f}"}</td>'
                        f'<td class="mono">{"—" if gr is None else f"{float(gr) * 100:.1f}%"}</td>'
                        f'</tr>'
                    )
                st.markdown(
                    f'<div class="saas-table-wrap"><table class="saas-table"><thead><tr>'
                    f'<th>Timestamp</th><th>Top-K</th><th>Model</th><th>Hit Rate</th><th>KW Cov</th><th>Token F1</th><th>Grounding</th>'
                    f'</tr></thead><tbody>{"".join(h_rows)}</tbody></table></div>',
                    unsafe_allow_html=True,
                )

        if report is None:
            render_empty_state("chart", "No evaluation results yet", "Click Run Evaluation above to measure real retrieval and grounding scores on your documents.")
            _render_eval_history()
            return

        s = report["summary"]
        kpis = [
            metric_card_html("Retrieval Hit Rate", f"{s['retrieval_hit_rate'] * 100:.1f}%", f"{s['retrieval_hits']}/{s['retrieval_evaluated']} in-scope hits", "activity"),
            metric_card_html("Avg Keyword Coverage", f"{s['avg_keyword_coverage'] * 100:.1f}%" if s["avg_keyword_coverage"] is not None else "N/A", f"LLM evaluated: {s['llm_evaluated']}/{s['total_questions']}", "check"),
            metric_card_html("Avg Token F1", f"{s['avg_token_f1']:.3f}" if s["avg_token_f1"] is not None else "N/A", "Content-word overlap", "chart"),
            metric_card_html("Avg Grounding Score", f"{s['avg_grounding_score'] * 100:.1f}%" if s["avg_grounding_score"] is not None else "N/A", "Grounded in context", "shield"),
        ]
        st.markdown(f'<div class="metric-grid metric-grid-4">{"".join(kpis)}</div>', unsafe_allow_html=True)

        df = pd.DataFrame(report["results"])
        df["hit_label"] = df["retrieval_hit"].map({True: "Hit", False: "Miss"}).fillna("Out of Scope")
        c_gold, c_rich, c_mid, c_dark = "#C6A15B", "#A98543", ("#B8B6B0" if IS_DARK else "#7A7872"), ("#5C5A55" if IS_DARK else "#191919")

        r1c1, r1c2 = st.columns(2)
        with r1c1:
            ch_ret = alt.Chart(df, title="Retrieval Performance").mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4).encode(
                x=alt.X("question_id:N", title="Question", sort=None),
                y=alt.Y("top_similarity_score:Q", title="Cosine Similarity", scale=alt.Scale(domain=[0, 1])),
                color=alt.Color("hit_label:N", title="Retrieval", scale=alt.Scale(domain=["Hit", "Miss", "Out of Scope"], range=[c_gold, c_dark, c_mid])),
                tooltip=["question_id:N", "category:N", "hit_label:N", alt.Tooltip("top_similarity_score:Q", format=".4f")],
            ).properties(height=240)
            st.altair_chart(_apply_altair_luxury(ch_ret, IS_DARK), width="stretch", theme=None)
        with r1c2:
            gr_df = df.dropna(subset=["grounding_score"])
            if not gr_df.empty:
                bars = alt.Chart(gr_df, title="Grounding Scores").mark_bar(cornerRadiusTopLeft=4, cornerRadiusTopRight=4, color=c_rich).encode(
                    x=alt.X("question_id:N", title="Question", sort=None),
                    y=alt.Y("grounding_score:Q", title="Grounding", scale=alt.Scale(domain=[0, 1])),
                    tooltip=["question_id:N", alt.Tooltip("grounding_score:Q", format=".3f"), "evaluation_result:N"],
                )
                rule = alt.Chart(pd.DataFrame({"y": [0.35]})).mark_rule(strokeDash=[5, 4], color=c_gold).encode(y="y:Q")
                st.altair_chart(_apply_altair_luxury((bars + rule).properties(height=240), IS_DARK), width="stretch", theme=None)

        rows = []
        for r in report["results"]:
            hit_h = "—" if r["retrieval_hit"] is None else (status_badge("Hit", "gold") if r["retrieval_hit"] else status_badge("Miss", "muted"))
            rows.append(
                f'<tr><td class="mono" style="font-weight:600;">{esc(r["question_id"])}</td>'
                f'<td><span class="badge badge-neutral">{esc(r["category"])}</span></td>'
                f'<td>{status_badge(r["evaluation_result"])}</td><td>{hit_h}</td>'
                f'<td class="mono">{esc(r["top_similarity_score"])}</td>'
                f'<td class="mono">{"—" if r["keyword_coverage"] is None else f"{r["keyword_coverage"]:.3f}"}</td>'
                f'<td class="mono">{"—" if r["token_f1"] is None else f"{r["token_f1"]:.3f}"}</td>'
                f'<td class="mono">{"—" if r["grounding_score"] is None else f"{r["grounding_score"]:.3f}"}</td>'
                f'<td>{esc(r["question"])}</td></tr>'
            )
        st.markdown(f'<div class="saas-table-wrap"><table class="saas-table"><thead><tr><th>ID</th><th>Category</th><th>Result</th><th>Hit</th><th>Top Sim</th><th>KW Cov</th><th>Token F1</th><th>Grounding</th><th>Question</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>', unsafe_allow_html=True)
        st.download_button("Download Report (JSON)", json.dumps(report, indent=2), "evaluation_results.json", "application/json", icon=":material/download:")
        st.markdown('<div style="height:0.5rem;"></div>', unsafe_allow_html=True)
        _render_eval_history()


# ---------------------------------------------------------------------------
# PAGE 6: SETTINGS (Profile + Delete Account + Preferences)
# ---------------------------------------------------------------------------
def render_settings_page() -> None:
    render_page_hero("settings", "Settings", "Manage your profile, account security, retrieval depth, and document preferences.")

    with _tour_spotlight_container("Settings", "Profile & Account Controls"):
        tab_prof, tab_prefs = st.tabs(["Profile", "Preferences"])

        with tab_prof:
            st.markdown(
                f'<div class="glass-card" style="display:flex;align-items:center;gap:1.1rem;">'
                f'<div class="profile-avatar-lg">{esc(user.initials)}</div>'
                f'<div><div style="font-size:1.1rem;font-weight:700;color:var(--text-primary);">{esc(user.full_name)}</div>'
                f'<div style="font-size:0.86rem;color:var(--text-secondary);">{esc(user.email)}</div>'
                f'<div style="font-size:0.75rem;color:var(--text-muted);margin-top:0.2rem;">Member since {esc(user.created_at)}</div></div>'
                f'</div>',
                unsafe_allow_html=True,
            )

            with st.form("edit_profile_form"):
                st.markdown('<div class="section-label" style="margin-top:0;">EDIT PROFILE</div>', unsafe_allow_html=True)
                new_name = st.text_input("Full name", value=user.full_name)
                st.text_input("Email address (read-only)", value=user.email, disabled=True)
                if st.form_submit_button("Save Profile", type="primary", icon=":material/save:"):
                    ok, msg, _ = auth.update_profile(user.user_id, new_name)
                    if ok:
                        _invalidate_auth_profile_cache()
                        st.toast(msg)
                        st.rerun()
                    else:
                        st.error(msg)

            st.markdown('<div class="section-label" style="margin-top:1rem;">ACCOUNT DELETION</div>', unsafe_allow_html=True)
            acceptances = auth.get_policy_acceptances(user.user_id)
            if acceptances:
                latest = acceptances[0]
                st.caption(f"Recorded policy acceptance: `{latest['policy_type']}` v{latest['policy_version']} on {latest['accepted_at']}.")
            with st.container(border=True):
                st.write("Permanently remove your account, uploaded documents, FAISS index, metadata, and chat history.")
                if st.button("Delete Account", icon=":material/delete_forever:", key="open_del_acct_btn"):
                    _delete_account_dialog(user)

        with tab_prefs:
            emb_s = "Loaded" if pipeline.embedding_model.is_loaded else "Standby"
            st.markdown(
                f'<div class="glass-card">'
                f'<div class="kv-row"><span class="kv-key">Embedding Model</span><span class="kv-val mono">{esc(pipeline.config.embedding_model_name)}</span></div>'
                f'<div class="kv-row"><span class="kv-key">Vector Dimension</span><span class="kv-val mono">{esc(stats["vector_db_dimension"] or "—")}</span></div>'
                f'<div class="kv-row"><span class="kv-key">Status</span><span class="kv-val">{status_badge(emb_s, "gold" if pipeline.embedding_model.is_loaded else "neutral")}</span></div>'
                f'</div>',
                unsafe_allow_html=True,
            )
            with st.form("prefs_form"):
                r1, r2 = st.columns(2)
                with r1:
                    n_topk = st.number_input("Retrieval Top-K", 1, 12, int(user.pref_top_k), 1)
                with r2:
                    n_score = st.slider("Minimum Similarity Threshold", 0.0, 1.0, float(user.pref_min_score), 0.05)
                d1, d2 = st.columns(2)
                with d1:
                    n_chunk = st.number_input("Chunk Size (characters)", 200, 2000, int(user.pref_chunk_size), 50)
                with d2:
                    n_overlap = st.number_input("Chunk Overlap (characters)", 0, 1950, int(user.pref_chunk_overlap), 10)
                b1, b2 = st.columns([1.4, 1.0])
                with b1:
                    saved = st.form_submit_button("Save Preferences", type="primary", icon=":material/save:", width="stretch")
                with b2:
                    reset = st.form_submit_button("Reset to Defaults", icon=":material/restart_alt:", width="stretch")

                if saved:
                    ok, msg = auth.update_user_preferences(user.user_id, int(n_topk), float(n_score), int(n_chunk), int(n_overlap))
                    if ok:
                        _invalidate_auth_profile_cache()
                        get_user_pipeline.clear()
                        _invalidate_user_caches()
                        st.toast(msg)
                        st.rerun()
                    else:
                        st.error(msg)
                if reset:
                    auth.update_user_preferences(
                        user.user_id,
                        _DEFAULT_PREFS["top_k"],
                        _DEFAULT_PREFS["min_similarity_score"],
                        _DEFAULT_PREFS["chunk_size"],
                        _DEFAULT_PREFS["chunk_overlap"],
                    )
                    _invalidate_auth_profile_cache()
                    get_user_pipeline.clear()
                    _invalidate_user_caches()
                    st.toast("Preferences reset to defaults.")
                    st.rerun()


# ---------------------------------------------------------------------------
# Render Authenticated Shell + Sticky Product Tour + Footer at Bottom
# ---------------------------------------------------------------------------
render_topbar()

_ROUTES = {
    "Dashboard": render_dashboard_page,
    "Chat Workspace": render_chat_page,
    "Documents": render_documents_page,
    "Knowledge Base": render_knowledge_base_page,
    "Evaluation": render_evaluation_page,
    "Settings": render_settings_page,
}

if st.session_state.nav_page in INFO_PAGES:
    render_info_page(st.session_state.nav_page, authenticated=True)
else:
    _ROUTES.get(st.session_state.nav_page, render_dashboard_page)()

if st.session_state.tour_active:
    _render_tour_bar(user)

render_footer(authenticated=True)
