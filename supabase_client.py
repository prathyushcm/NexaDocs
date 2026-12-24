"""Secure Supabase client factory (per-session, RLS-enforced, publishable key only).

Security invariants:
- NEVER expose or embed a Supabase `service_role` / secret key in frontend/Streamlit code.
- NEVER share one globally `@st.cache_resource`-cached authenticated client across users.
- Every authenticated database request must attach the individual user's JWT so PostgreSQL
  Row Level Security (`auth.uid()`) is strictly enforced.
"""

from __future__ import annotations

import base64
import json
import os
from typing import Any

import requests
import streamlit as st
from supabase import Client, ClientOptions, create_client


def _looks_like_service_role_key(key: str) -> bool:
    """Best-effort guard rejecting obvious Supabase secret/service-role keys."""
    if not key:
        return False
    if key.startswith("sb_secret_"):
        return True
    parts = key.split(".")
    if len(parts) == 3:
        try:
            padded = parts[1] + "=" * (-len(parts[1]) % 4)
            payload = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
            if isinstance(payload, dict) and payload.get("role") == "service_role":
                return True
        except Exception:
            return False
    return False


def _read_secret(name: str) -> str:
    """Read a non-empty config value from Streamlit secrets first, then env vars."""
    try:
        if name in st.secrets:
            val = str(st.secrets[name] or "").strip()
            if val:
                return val
    except Exception:
        pass
    return os.getenv(name, "").strip()


def get_supabase_config() -> tuple[str, str]:
    """Return `(supabase_url, publishable_or_anon_key)` without logging secret values."""
    url = _read_secret("SUPABASE_URL").rstrip("/")
    key = _read_secret("SUPABASE_KEY") or _read_secret("SUPABASE_ANON_KEY")
    if _looks_like_service_role_key(key):
        raise ValueError(
            "Refusing to initialize frontend Supabase client with a service_role/secret key. "
            "Configure the public publishable/anon key instead."
        )
    return url, key


def get_supabase_storage_bucket() -> str:
    return _read_secret("SUPABASE_STORAGE_BUCKET") or "nexadocs-files"


def is_supabase_configured() -> bool:
    """Return True when Supabase should be used as the primary auth backend."""
    forced = os.getenv("AUTH_BACKEND", "auto").strip().lower()
    if forced == "sqlite":
        return False
    try:
        url, key = get_supabase_config()
    except ValueError:
        return False
    configured = bool(url and key and url.startswith(("https://", "http://")))
    if forced == "supabase":
        return True
    return configured


def create_supabase_client(access_token: str | None = None) -> Client:
    """Create a fresh, uncached Supabase client scoped optionally to one user's JWT.

    Passing the JWT via `ClientOptions.headers` ensures BOTH PostgREST and Storage
    requests carry `Authorization: Bearer <access_token>` so RLS is enforced everywhere.
    """
    url, key = get_supabase_config()
    if not url or not key:
        raise ValueError("Supabase URL and publishable/anon key are not configured.")

    headers: dict[str, str] = {}
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    opts = ClientOptions(
        headers=headers,
        auto_refresh_token=False,
        persist_session=False,
    )
    client = create_client(url, key, options=opts)
    if access_token:
        client.postgrest.auth(access_token)
    return client


def get_supabase_client() -> Client:
    """Backward-compatible wrapper returning a fresh anon client (never shared across users)."""
    return create_supabase_client()


def test_supabase_connection() -> tuple[bool, str]:
    """Perform a real lightweight Auth health check against the configured Supabase project."""
    try:
        url, key = get_supabase_config()
        if not url or not key:
            return False, "Connection failed: SUPABASE_URL or SUPABASE_KEY is missing."
        resp = requests.get(
            f"{url}/auth/v1/health",
            headers={"apikey": key},
            timeout=8,
        )
        if resp.status_code == 200:
            return True, "Connected to Supabase Auth successfully."
        return False, f"Supabase Auth returned HTTP {resp.status_code}."
    except ValueError as err:
        return False, f"Configuration error: {err}"
    except requests.RequestException as err:
        return False, f"Network error reaching Supabase: {err}"
    except Exception as err:
        return False, f"Connection failed: {err}"
