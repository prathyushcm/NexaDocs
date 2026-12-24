"""Supabase Authentication, RLS-scoped Profile & App Data Service for NexaDocs.

Security design:
- Uses a fresh, uncached Supabase publishable-key client per operation.
- Never stores or exposes `SUPABASE_SERVICE_ROLE_KEY` or plaintext passwords.
- Applies each authenticated user's own JWT (`postgrest.auth(access_token)`) so
  PostgreSQL Row Level Security (`auth.uid()`) is strictly enforced on every query.
- Never places authentication tokens in URL query parameters.
- Gracefully reports missing optional tables/columns when dashboard schemas differ
  from `supabase/migrations/001_initial_schema.sql` — never fakes persisted writes.
"""

from __future__ import annotations

import logging
import os
import re
import secrets
import time
from datetime import datetime, timezone
from typing import Any, Callable

from config.settings import settings
from src.auth.auth_service import (
    UserProfile,
    is_valid_user_id,
    validate_email,
    validate_password_strength,
)
from src.utils.email_service import get_app_base_url
from supabase_client import create_supabase_client

logger = logging.getLogger("nexadocs.supabase_auth")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _classify_auth_error(exc: Exception) -> str:
    """Translate Supabase / HTTP errors into clear, safe user-facing messages."""
    raw = str(exc or "").strip()
    low = raw.lower()
    if any(k in low for k in ("invalid login credentials", "invalid credentials", "invalid email or password")):
        return "Invalid email address or password."
    if any(k in low for k in ("email not confirmed", "not verified", "confirm your email")):
        return "Please confirm your email address using the verification link sent to your inbox before signing in."
    if any(k in low for k in ("already registered", "already exists", "user already")):
        return "An account with this email address already exists."
    if any(k in low for k in ("rate limit", "too many requests", "over_email_send_rate_limit", "429")):
        return "Too many requests. Please wait a few minutes and try again."
    if any(k in low for k in ("jwt expired", "token is expired", "invalid jwt", "refresh token not found")):
        return "Your session has expired. Please sign in again."
    if any(k in low for k in ("otp_expired", "token has expired", "invalid or expired", "recovery", "pkce", "code verifier", "invalid auth code")):
        return "This password reset link is invalid or has expired. Please request a new reset email."
    if any(k in low for k in ("password", "weak", "at least")):
        return "Password does not meet security requirements (8+ chars, uppercase, lowercase, and number)."
    if any(k in low for k in ("connect", "timeout", "timed out", "name or service not known", "nodename", "network", "unreachable", "ssl")):
        return "Could not reach Supabase right now. Check your internet connection and Supabase project URL."
    return "Authentication request failed. Please check your details and try again."


def _is_missing_relation_or_column(exc: Exception) -> bool:
    low = str(exc or "").lower()
    return any(
        tok in low
        for tok in (
            "does not exist",
            "could not find the table",
            "could not find the column",
            "pgrst204",
            "pgrst205",
            "42p01",
            "42703",
        )
    )


_LOG_EMAIL_RE = re.compile(r"\b[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}\b")
_LOG_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]*")
_LOG_BEARER_RE = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-+/=]+")
_LOG_SECRET_KEY_RE = re.compile(r"\b(?:sb_secret_[A-Za-z0-9_\-]+|AIza[0-9A-Za-z\-_]{20,})\b")
_LOG_KV_SECRET_RE = re.compile(
    r"(?i)\b(password|passwd|access_token|refresh_token|token|secret|api[_-]?key|smtp_password|authorization)\s*([:=])\s*[^\s,;\"']+"
)


def _sanitize_log_text(value: Any, max_len: int = 240) -> str:
    """Strip control chars and redact potential secrets, tokens, keys, or emails for logs."""
    if value is None:
        return ""
    text = re.sub(r"[\r\n\t\x00]+", " ", str(value)).strip()
    if not text:
        return ""
    text = _LOG_BEARER_RE.sub("Bearer [REDACTED]", text)
    text = _LOG_JWT_RE.sub("[REDACTED_JWT]", text)
    text = _LOG_SECRET_KEY_RE.sub("[REDACTED_KEY]", text)
    text = _LOG_KV_SECRET_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}[REDACTED]", text)
    text = _LOG_EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    return text[:max_len]


def _extract_pg_error_info(exc: Exception) -> dict[str, str]:
    """Safely extract PostgREST / PostgreSQL error fields from an exception."""
    payload = exc.args[0] if (getattr(exc, "args", None) and isinstance(exc.args[0], dict)) else {}
    code = getattr(exc, "code", None)
    if code is None:
        code = payload.get("code")
    message = getattr(exc, "message", None)
    if message is None:
        message = payload.get("message")
    if not message:
        message = str(exc or "")
    details = getattr(exc, "details", None)
    if details is None:
        details = payload.get("details")
    hint = getattr(exc, "hint", None)
    if hint is None:
        hint = payload.get("hint")

    return {
        "code": _sanitize_log_text(code, 32),
        "message": _sanitize_log_text(message, 240),
        "details": _sanitize_log_text(details, 240),
        "hint": _sanitize_log_text(hint, 240),
    }


def _classify_support_ticket_error(exc: Exception, info: dict[str, str]) -> str:
    """Map PostgreSQL / PostgREST support_tickets errors cleanly without auth mislabeling."""
    code = (info.get("code") or "").upper()
    raw_low = f"{info.get('code', '')} {info.get('message', '')} {str(exc or '')}".lower()

    if code == "42501" or "row-level security" in raw_low or "permission denied" in raw_low:
        return "Could not save your support ticket due to database permission rules. Please sign out, sign in again, or contact support directly."
    if code == "23503" or "foreign key constraint" in raw_low:
        return "Could not link your support ticket to your user profile. Please try again later or contact support directly."
    if code == "23514" or "check constraint" in raw_low:
        return "One or more support ticket fields did not meet the database validation rules. Please check your email, subject, and message."
    if code == "23502" or "not-null constraint" in raw_low or "null value in column" in raw_low:
        return "A required support ticket field was missing. Please review your input and try again."
    if code == "23505" or "duplicate key value" in raw_low:
        return "A duplicate support ticket reference occurred. Please submit your request again."
    if code == "PGRST301" or any(k in raw_low for k in ("jwt expired", "token is expired", "invalid jwt", "refresh token not found")):
        return "Your session has expired. Please sign in again."
    if any(k in raw_low for k in ("connect", "timeout", "timed out", "name or service not known", "nodename", "network", "unreachable", "ssl")):
        return "Could not reach Supabase right now. Check your internet connection and Supabase project URL."
    return "Could not save your support ticket right now. Please try again later."


def _extract_attr(obj: Any, name: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


class SupabaseAuthService:
    """Supabase Auth adapter mirroring the NexaDocs `AuthService` interface."""

    backend_name: str = "supabase"

    def __init__(
        self,
        *,
        client_factory: Callable[[str | None], Any] = create_supabase_client,
        token_provider: Callable[[], str | None] | None = None,
    ) -> None:
        self._client_factory = client_factory
        self._token_provider = token_provider
        self._conversation_cache: dict[str, str] = {}

    def _tok(self, explicit: str | None = None) -> str | None:
        if explicit:
            return explicit
        if self._token_provider is not None:
            return self._token_provider()
        return None

    def _anon_client(self) -> Any:
        return self._client_factory(None)

    def _user_client(self, access_token: str | None = None) -> Any:
        tok = self._tok(access_token)
        if not tok:
            raise PermissionError("Missing authenticated session token.")
        return self._client_factory(tok)

    # ------------------------------------------------------------------
    # Registration, Sign In, Token Refresh, Logout & Password Reset
    # ------------------------------------------------------------------
    def register_user(
        self,
        full_name: str,
        email: str,
        password: str,
        confirm_password: str,
        accepted_privacy_version: str | None = None,
        accepted_terms: bool = False,
    ) -> tuple[bool, str, UserProfile | None]:
        """Register a user in Supabase Auth (never stores plaintext password)."""
        name = (full_name or "").strip()
        if len(name) < 2 or len(name) > 100:
            return False, "Please enter your full name (2–100 characters).", None

        ok_email, norm_email = validate_email(email)
        if not ok_email:
            return False, norm_email, None

        ok_pw, pw_msg = validate_password_strength(password)
        if not ok_pw:
            return False, pw_msg, None

        if password != confirm_password:
            return False, "Passwords do not match.", None

        metadata: dict[str, Any] = {"full_name": name}
        if accepted_privacy_version:
            metadata["accepted_privacy_version"] = str(accepted_privacy_version)[:32]
            metadata["policy_accepted_at"] = _utc_now_iso()
        if accepted_terms:
            metadata["accepted_terms"] = True

        try:
            client = self._anon_client()
            opts: dict[str, Any] = {"data": metadata}
            redirect_url = get_app_base_url()
            if redirect_url:
                opts["email_redirect_to"] = redirect_url
            resp = client.auth.sign_up(
                {
                    "email": norm_email,
                    "password": password,
                    "options": opts,
                }
            )
        except Exception as exc:
            logger.warning("Supabase sign_up failed: %s", type(exc).__name__)
            return False, _classify_auth_error(exc), None

        user_obj = _extract_attr(resp, "user")
        session_obj = _extract_attr(resp, "session")
        user_id = str(_extract_attr(user_obj, "id", "") or "")
        identities = _extract_attr(user_obj, "identities")

        # Supabase returns an empty identities list when email already exists (anti-enumeration)
        if isinstance(identities, list) and len(identities) == 0:
            return False, "An account with this email address already exists.", None

        if not user_id or not is_valid_user_id(user_id):
            return False, "Account registration did not return a valid user ID. Please try again.", None

        if session_obj is not None:
            access_token = str(_extract_attr(session_obj, "access_token", "") or "")
            if access_token:
                self._ensure_profile_row(user_id, name, norm_email, access_token)
                self._flush_policy_acceptance_from_metadata(user_id, metadata, access_token)
            profile = self.fetch_profile(user_id, access_token, fallback_email=norm_email, fallback_meta=metadata)
            return True, "Account created successfully. Please sign in to continue.", profile

        return (
            True,
            "Account created! Please check your email inbox and confirm your address before signing in.",
            UserProfile(
                user_id=user_id,
                full_name=name,
                email=norm_email,
                created_at=_utc_now_iso(),
                onboarding_completed=False,
                theme_preference="dark",
                pref_top_k=int(settings.top_k),
                pref_min_score=float(settings.min_similarity_score),
                pref_chunk_size=int(settings.chunk_size),
                pref_chunk_overlap=int(settings.chunk_overlap),
            ),
        )

    def authenticate_user_session(
        self,
        email: str,
        password: str,
    ) -> tuple[bool, str, dict[str, Any] | None, UserProfile | None]:
        """Sign in via Supabase Auth and return a session bundle (kept server/session-side only)."""
        ok_email, norm_email = validate_email(email)
        if not ok_email or not password:
            return False, "Invalid email address or password.", None, None

        try:
            client = self._anon_client()
            resp = client.auth.sign_in_with_password({"email": norm_email, "password": password})
        except Exception as exc:
            logger.warning("Supabase sign_in failed: %s", type(exc).__name__)
            return False, _classify_auth_error(exc), None, None

        user_obj = _extract_attr(resp, "user")
        session_obj = _extract_attr(resp, "session")
        user_id = str(_extract_attr(user_obj, "id", "") or "")
        access_token = str(_extract_attr(session_obj, "access_token", "") or "")
        refresh_token = str(_extract_attr(session_obj, "refresh_token", "") or "")
        expires_at = _extract_attr(session_obj, "expires_at")

        if not user_id or not is_valid_user_id(user_id) or not access_token:
            return False, "Sign-in succeeded but no valid session was returned. Confirm your email and retry.", None, None

        # Check email confirmation if confirmed_at / email_confirmed_at is present and empty
        confirmed_at = _extract_attr(user_obj, "email_confirmed_at") or _extract_attr(user_obj, "confirmed_at")
        if confirmed_at is None and "email_confirmed_at" in (user_obj if isinstance(user_obj, dict) else vars(user_obj) if hasattr(user_obj, "__dict__") else {}):
            return False, "Please confirm your email address before signing in.", None, None

        meta = _extract_attr(user_obj, "user_metadata") or {}
        if not isinstance(meta, dict):
            meta = {}
        display_name = str(meta.get("full_name") or norm_email.split("@")[0])

        bundle = {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_at": float(expires_at) if expires_at is not None else (time.time() + 3600),
            "user_id": user_id,
        }
        self._ensure_profile_row(user_id, display_name, norm_email, access_token)
        self._flush_policy_acceptance_from_metadata(user_id, meta, access_token)
        profile = self.fetch_profile(user_id, access_token, fallback_email=norm_email, fallback_meta=meta)
        return True, "Signed in successfully.", bundle, profile

    def authenticate_user(
        self,
        email: str,
        password: str,
        remember: bool = False,
    ) -> tuple[bool, str, str | None, UserProfile | None]:
        ok, msg, bundle, profile = self.authenticate_user_session(email, password)
        return ok, msg, (bundle["access_token"] if bundle else None), profile

    def refresh_tokens(self, refresh_token: str) -> dict[str, Any] | None:
        if not refresh_token:
            return None
        try:
            client = self._anon_client()
            resp = client.auth.refresh_session(refresh_token)
            session_obj = _extract_attr(resp, "session")
            user_obj = _extract_attr(resp, "user")
            access_token = str(_extract_attr(session_obj, "access_token", "") or "")
            new_refresh = str(_extract_attr(session_obj, "refresh_token", "") or refresh_token)
            user_id = str(_extract_attr(user_obj, "id", "") or "")
            expires_at = _extract_attr(session_obj, "expires_at")
            if not access_token or not user_id:
                return None
            return {
                "access_token": access_token,
                "refresh_token": new_refresh,
                "expires_at": float(expires_at) if expires_at is not None else (time.time() + 3600),
                "user_id": user_id,
            }
        except Exception as exc:
            logger.warning("Supabase token refresh failed: %s", type(exc).__name__)
            return None

    def validate_session_bundle(
        self,
        bundle: dict[str, Any] | None,
    ) -> tuple[UserProfile | None, dict[str, Any] | None]:
        """Validate session JWT and transparently refresh when close to expiry."""
        if not bundle or not bundle.get("access_token"):
            return None, None

        active_bundle = dict(bundle)
        expires_at = float(active_bundle.get("expires_at") or 0)
        if expires_at and (expires_at - time.time()) <= 60:
            refreshed = self.refresh_tokens(str(active_bundle.get("refresh_token") or ""))
            if refreshed is None:
                return None, None
            active_bundle = refreshed

        access_token = str(active_bundle["access_token"])
        try:
            client = self._anon_client()
            resp = client.auth.get_user(access_token)
            user_obj = _extract_attr(resp, "user")
            user_id = str(_extract_attr(user_obj, "id", "") or "")
            email = str(_extract_attr(user_obj, "email", "") or "")
            meta = _extract_attr(user_obj, "user_metadata") or {}
            if not user_id or not is_valid_user_id(user_id):
                return None, None
            profile = self.fetch_profile(user_id, access_token, fallback_email=email, fallback_meta=meta if isinstance(meta, dict) else {})
            active_bundle["user_id"] = user_id
            return profile, active_bundle
        except Exception as exc:
            # One refresh attempt if access token expired unexpectedly
            refreshed = self.refresh_tokens(str(active_bundle.get("refresh_token") or ""))
            if refreshed is not None:
                try:
                    resp = self._anon_client().auth.get_user(refreshed["access_token"])
                    user_obj = _extract_attr(resp, "user")
                    user_id = str(_extract_attr(user_obj, "id", "") or "")
                    email = str(_extract_attr(user_obj, "email", "") or "")
                    meta = _extract_attr(user_obj, "user_metadata") or {}
                    if user_id and is_valid_user_id(user_id):
                        profile = self.fetch_profile(user_id, refreshed["access_token"], fallback_email=email, fallback_meta=meta if isinstance(meta, dict) else {})
                        return profile, refreshed
                except Exception:
                    pass
            logger.warning("Supabase session validation failed: %s", type(exc).__name__)
            return None, None

    def validate_session(self, raw_token: str | None) -> UserProfile | None:
        if not raw_token:
            return None
        profile, _ = self.validate_session_bundle({"access_token": raw_token})
        return profile

    def revoke_session(self, raw_token: str | None = None) -> None:
        tok = self._tok(raw_token)
        if not tok:
            return
        try:
            client = self._user_client(tok)
            client.auth.sign_out()
        except Exception as exc:
            logger.info("Supabase sign_out completed with notice: %s", type(exc).__name__)

    def send_password_reset_email(self, email: str, redirect_to: str | None = None) -> tuple[bool, str]:
        ok_email, norm_email = validate_email(email)
        if not ok_email:
            return False, norm_email
        target_redirect = (redirect_to or "").strip() or get_app_base_url()
        try:
            client = self._anon_client()
            opts = {"redirect_to": target_redirect} if target_redirect else {}
            client.auth.reset_password_for_email(norm_email, opts)
            # Non-enumerating confirmation message
            return True, "If an account exists for that email address, a password reset link has been sent."
        except Exception as exc:
            logger.warning("Supabase password reset failed: %s", type(exc).__name__)
            return False, _classify_auth_error(exc)

    def verify_email_confirmation_token_hash(
        self,
        token_hash: str,
        otp_type: str = "signup",
    ) -> tuple[bool, str]:
        """Verify a signup/email confirmation `?token_hash=...&type=signup` link server-side."""
        th = (token_hash or "").strip()
        if not th:
            return False, "This confirmation link is invalid or has expired. Please try signing in or request a new email."
        safe_type = otp_type if otp_type in ("signup", "email") else "signup"
        try:
            client = self._anon_client()
            client.auth.verify_otp({"token_hash": th, "type": safe_type})
            return True, "Your email address has been confirmed! Please sign in to continue."
        except Exception as exc:
            logger.warning("Supabase email confirmation failed: %s", type(exc).__name__)
            return False, "This confirmation link is invalid or has expired. If you already confirmed your email, please sign in."

    def _bundle_from_auth_response(self, resp: Any) -> dict[str, Any] | None:
        """Build a session bundle from a Supabase Auth response without logging tokens."""
        session_obj = _extract_attr(resp, "session")
        user_obj = _extract_attr(resp, "user")
        access_token = str(_extract_attr(session_obj, "access_token", "") or "")
        refresh_token = str(_extract_attr(session_obj, "refresh_token", "") or "")
        user_id = str(_extract_attr(user_obj, "id", "") or "")
        expires_at = _extract_attr(session_obj, "expires_at")
        if not access_token or not refresh_token or not user_id or not is_valid_user_id(user_id):
            return None
        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "expires_at": float(expires_at) if expires_at is not None else (time.time() + 3600),
            "user_id": user_id,
        }

    def exchange_recovery_code(self, auth_code: str) -> tuple[bool, str, dict[str, Any] | None]:
        """Exchange a one-time PKCE `?code=` redirect parameter for a recovery session bundle."""
        code = (auth_code or "").strip()
        if not code:
            return False, "This password reset link is invalid or has expired. Please request a new reset email.", None
        try:
            client = self._anon_client()
            resp = client.auth.exchange_code_for_session({"auth_code": code})
            bundle = self._bundle_from_auth_response(resp)
            if not bundle:
                return False, "This password reset link is invalid or has expired. Please request a new reset email.", None
            return True, "Recovery link verified. Set your new password below.", bundle
        except Exception as exc:
            logger.warning("Supabase recovery code exchange failed: %s", type(exc).__name__)
            return False, "This password reset link is invalid or has expired. Please request a new reset email.", None

    def verify_recovery_token_hash(self, token_hash: str) -> tuple[bool, str, dict[str, Any] | None]:
        """Verify a Supabase `?token_hash=...&type=recovery` email link server-side."""
        th = (token_hash or "").strip()
        if not th:
            return False, "This password reset link is invalid or has expired. Please request a new reset email.", None
        try:
            client = self._anon_client()
            resp = client.auth.verify_otp({"token_hash": th, "type": "recovery"})
            bundle = self._bundle_from_auth_response(resp)
            if not bundle:
                return False, "This password reset link is invalid or has expired. Please request a new reset email.", None
            return True, "Recovery link verified. Set your new password below.", bundle
        except Exception as exc:
            logger.warning("Supabase recovery OTP verification failed: %s", type(exc).__name__)
            return False, "This password reset link is invalid or has expired. Please request a new reset email.", None

    def update_password(
        self,
        new_password: str,
        confirm_password: str,
        recovery_bundle: dict[str, Any] | None,
    ) -> tuple[bool, str]:
        """Update the authenticated user's password using a short-lived recovery session bundle."""
        ok_pw, pw_msg = validate_password_strength(new_password)
        if not ok_pw:
            return False, pw_msg
        if new_password != confirm_password:
            return False, "Passwords do not match."
        if not recovery_bundle:
            return False, "Your password recovery session is missing or expired. Please request a new reset email."

        access_token = str(recovery_bundle.get("access_token") or "")
        refresh_token = str(recovery_bundle.get("refresh_token") or "")
        expires_at = float(recovery_bundle.get("expires_at") or 0)
        if not access_token or not refresh_token:
            return False, "Your password recovery session is invalid. Please request a new reset email."
        if expires_at and expires_at <= time.time():
            return False, "Your password reset link has expired. Please request a new reset email."

        client = None
        try:
            client = self._anon_client()
            client.auth.set_session(access_token, refresh_token)
            client.auth.update_user({"password": new_password})
            return True, "Your password has been updated successfully. Please sign in with your new password."
        except Exception as exc:
            logger.warning("Supabase password update failed: %s", type(exc).__name__)
            return False, _classify_auth_error(exc)
        finally:
            if client is not None:
                try:
                    client.auth.sign_out()
                except Exception:
                    pass

    # ------------------------------------------------------------------
    # Profiles, Preferences & Policy Acceptances (RLS via User JWT)
    # ------------------------------------------------------------------
    def _ensure_profile_row(self, user_id: str, full_name: str, email: str, access_token: str) -> None:
        if not is_valid_user_id(user_id):
            return
        try:
            client = self._user_client(access_token)
            existing = client.table("profiles").select("id").eq("id", user_id).execute()
            rows = _extract_attr(existing, "data") or []
            if rows:
                return
            client.table("profiles").insert(
                {
                    "id": user_id,
                    "full_name": full_name[:100] if len(full_name) >= 2 else "NexaDocs User",
                    "email": email,
                }
            ).execute()
        except Exception as exc:
            if not _is_missing_relation_or_column(exc):
                logger.warning("Profile bootstrap warning: %s", type(exc).__name__)

    def _row_to_profile(
        self,
        user_id: str,
        row: dict[str, Any] | None,
        fallback_email: str = "",
        fallback_meta: dict[str, Any] | None = None,
    ) -> UserProfile:
        meta = fallback_meta or {}
        src = row or {}
        full_name = str(src.get("full_name") or meta.get("full_name") or fallback_email.split("@")[0] or "NexaDocs User")
        email = str(src.get("email") or fallback_email)
        created_at = str(src.get("created_at") or _utc_now_iso())
        return UserProfile(
            user_id=user_id,
            full_name=full_name,
            email=email,
            created_at=created_at,
            onboarding_completed=bool(src.get("onboarding_completed", False)),
            theme_preference="light" if src.get("theme_preference") == "light" else "dark",
            pref_top_k=int(src.get("pref_top_k") or settings.top_k),
            pref_min_score=float(src["pref_min_score"]) if src.get("pref_min_score") is not None else float(settings.min_similarity_score),
            pref_chunk_size=int(src.get("pref_chunk_size") or settings.chunk_size),
            pref_chunk_overlap=int(src["pref_chunk_overlap"]) if src.get("pref_chunk_overlap") is not None else int(settings.chunk_overlap),
        )

    def fetch_profile(
        self,
        user_id: str,
        access_token: str | None = None,
        *,
        fallback_email: str = "",
        fallback_meta: dict[str, Any] | None = None,
    ) -> UserProfile:
        if not is_valid_user_id(user_id):
            raise PermissionError("Invalid user identifier.")
        try:
            client = self._user_client(access_token)
            resp = client.table("profiles").select("*").eq("id", user_id).limit(1).execute()
            rows = _extract_attr(resp, "data") or []
            row = rows[0] if rows else None
            return self._row_to_profile(user_id, row, fallback_email=fallback_email, fallback_meta=fallback_meta)
        except Exception as exc:
            logger.warning("Profile read fallback used: %s", type(exc).__name__)
            return self._row_to_profile(user_id, None, fallback_email=fallback_email, fallback_meta=fallback_meta)

    def _safe_update_profile(self, user_id: str, fields: dict[str, Any], access_token: str | None = None) -> tuple[bool, str]:
        if not is_valid_user_id(user_id):
            return False, "Unauthorized account request."
        try:
            client = self._user_client(access_token)
            client.table("profiles").update(fields).eq("id", user_id).execute()
            return True, "Updated."
        except Exception as exc:
            if _is_missing_relation_or_column(exc):
                logger.info("Optional profile column not yet present in Supabase dashboard: %s", list(fields.keys()))
                return False, "Some profile preference columns are not yet added to your Supabase `profiles` table."
            logger.warning("Profile update failed: %s", type(exc).__name__)
            return False, _classify_auth_error(exc)

    def update_profile(self, user_id: str, full_name: str, access_token: str | None = None) -> tuple[bool, str, UserProfile | None]:
        name = (full_name or "").strip()
        if len(name) < 2 or len(name) > 100:
            return False, "Full name must be between 2 and 100 characters.", None
        ok, msg = self._safe_update_profile(user_id, {"full_name": name}, access_token)
        if not ok:
            return False, msg, None
        return True, "Profile updated.", self.fetch_profile(user_id, access_token)

    def set_onboarding_completed(self, user_id: str, completed: bool = True, access_token: str | None = None) -> None:
        self._safe_update_profile(user_id, {"onboarding_completed": bool(completed)}, access_token)

    def set_theme_preference(self, user_id: str, theme: str, access_token: str | None = None) -> None:
        mode = "light" if theme == "light" else "dark"
        self._safe_update_profile(user_id, {"theme_preference": mode}, access_token)

    def update_user_preferences(
        self,
        user_id: str,
        top_k: int,
        min_score: float,
        chunk_size: int,
        chunk_overlap: int,
        access_token: str | None = None,
    ) -> tuple[bool, str]:
        if chunk_overlap >= chunk_size:
            return False, "Chunk overlap must be smaller than chunk size."
        ok, msg = self._safe_update_profile(
            user_id,
            {
                "pref_top_k": int(top_k),
                "pref_min_score": float(min_score),
                "pref_chunk_size": int(chunk_size),
                "pref_chunk_overlap": int(chunk_overlap),
            },
            access_token,
        )
        return (True, "Preferences saved.") if ok else (False, msg)

    def _flush_policy_acceptance_from_metadata(self, user_id: str, metadata: dict[str, Any], access_token: str) -> None:
        version = metadata.get("accepted_privacy_version")
        if not version:
            return
        accepted_at = metadata.get("policy_accepted_at") or _utc_now_iso()
        records = [
            {"user_id": user_id, "policy_type": "privacy_policy", "policy_version": str(version)[:32], "accepted_at": accepted_at}
        ]
        if metadata.get("accepted_terms"):
            records.append(
                {"user_id": user_id, "policy_type": "terms_of_service", "policy_version": str(version)[:32], "accepted_at": accepted_at}
            )
        try:
            client = self._user_client(access_token)
            for rec in records:
                client.table("policy_acceptances").upsert(
                    rec,
                    on_conflict="user_id,policy_type,policy_version",
                ).execute()
        except Exception as exc:
            if not _is_missing_relation_or_column(exc):
                logger.warning("Policy acceptance sync warning: %s", type(exc).__name__)

    def get_policy_acceptances(self, user_id: str, access_token: str | None = None) -> list[dict[str, str]]:
        if not is_valid_user_id(user_id):
            return []
        try:
            client = self._user_client(access_token)
            resp = (
                client.table("policy_acceptances")
                .select("policy_type, policy_version, accepted_at")
                .eq("user_id", user_id)
                .order("accepted_at", desc=True)
                .execute()
            )
            return list(_extract_attr(resp, "data") or [])
        except Exception as exc:
            if _is_missing_relation_or_column(exc):
                return []
            logger.warning("Policy acceptance read warning: %s", type(exc).__name__)
            return []

    def delete_user_record(self, user_id: str, password: str, access_token: str | None = None) -> tuple[bool, str]:
        """Refuse fake frontend auth deletion; require server-side admin Edge Function."""
        if not is_valid_user_id(user_id):
            return False, "Unauthorized account request."
        return (
            False,
            "Deleting a Supabase Auth account securely requires a server-side Edge Function using the "
            "service-role key (never exposed in the frontend). See docs/PRODUCTION_SETUP.md or contact support.",
        )

    # ------------------------------------------------------------------
    # Support Tickets, Chat History & Evaluation Runs (RLS-safe)
    # ------------------------------------------------------------------
    def create_support_ticket(
        self,
        email: str,
        subject: str,
        message: str,
        *,
        user_id: str | None = None,
        honeypot: str = "",
        access_token: str | None = None,
    ) -> tuple[bool, str, str | None]:
        if (honeypot or "").strip():
            return False, "Submission could not be processed.", None
        ok_email, norm_email = validate_email(email)
        if not ok_email:
            return False, norm_email, None
        clean_subj = (subject or "").strip()
        if len(clean_subj) < 3 or len(clean_subj) > 160:
            return False, "Subject must be between 3 and 160 characters.", None
        clean_msg = (message or "").strip()
        if len(clean_msg) < 10 or len(clean_msg) > 4000:
            return False, "Message must be between 10 and 4,000 characters.", None

        if user_id is not None and not is_valid_user_id(user_id):
            logger.warning("Support ticket insert blocked: invalid user identifier format.")
            return False, "Unauthorized support request. Please sign in again.", None

        safe_uid = user_id if user_id else None
        tok = self._tok(access_token)
        if safe_uid:
            if not tok:
                logger.warning("Support ticket insert blocked: authenticated user_id provided without access token.")
                return False, "Your session has expired. Please sign in again.", None
            client = self._user_client(tok)
        else:
            client = self._anon_client()

        ticket_ref = f"NX-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{secrets.token_hex(3).upper()}"
        try:
            # Use returning="minimal" because ticket_ref is generated client-side;
            # avoids unnecessary RETURNING * SELECT RLS check on insert (required for anon inserts).
            client.table("support_tickets").insert(
                {
                    "ticket_ref": ticket_ref,
                    "user_id": safe_uid,
                    "email": norm_email,
                    "subject": clean_subj,
                    "message": clean_msg,
                    "status": "open",
                },
                returning="minimal",
            ).execute()
            return True, f"Support request saved. Reference: {ticket_ref}", ticket_ref
        except Exception as exc:
            info = _extract_pg_error_info(exc)
            logger.warning(
                "Support ticket insert failed: exc=%s code=%s message=%s details=%s hint=%s",
                type(exc).__name__,
                info["code"] or "none",
                info["message"] or "none",
                info["details"] or "none",
                info["hint"] or "none",
            )
            if _is_missing_relation_or_column(exc):
                return False, "The `support_tickets` table has not been created in Supabase yet. Contact support directly via email.", None
            return False, _classify_support_ticket_error(exc, info), None

    def list_user_support_tickets(self, user_id: str, access_token: str | None = None) -> list[dict[str, Any]]:
        if not is_valid_user_id(user_id):
            return []
        try:
            client = self._user_client(access_token)
            resp = (
                client.table("support_tickets")
                .select("ticket_ref, subject, status, created_at")
                .eq("user_id", user_id)
                .order("created_at", desc=True)
                .limit(25)
                .execute()
            )
            return list(_extract_attr(resp, "data") or [])
        except Exception:
            return []

    def _get_or_create_conversation(self, user_id: str, access_token: str | None = None) -> str | None:
        if user_id in self._conversation_cache:
            return self._conversation_cache[user_id]
        try:
            client = self._user_client(access_token)
            existing = (
                client.table("chat_conversations")
                .select("id")
                .eq("user_id", user_id)
                .order("updated_at", desc=True)
                .limit(1)
                .execute()
            )
            rows = _extract_attr(existing, "data") or []
            if rows:
                cid = str(rows[0]["id"])
                self._conversation_cache[user_id] = cid
                return cid
            created = client.table("chat_conversations").insert({"user_id": user_id, "title": "Primary Workspace"}).execute()
            crows = _extract_attr(created, "data") or []
            if crows:
                cid = str(crows[0]["id"])
                self._conversation_cache[user_id] = cid
                return cid
        except Exception as exc:
            if not _is_missing_relation_or_column(exc):
                logger.warning("Conversation lookup warning: %s", type(exc).__name__)
        return None

    def append_chat_message(
        self,
        user_id: str,
        role: str,
        content: str,
        sources: list[dict[str, Any]] | None = None,
        retrieved_chunks: list[dict[str, Any]] | None = None,
        llm_error: str | None = None,
        access_token: str | None = None,
    ) -> Any:
        if not is_valid_user_id(user_id):
            raise PermissionError("Unauthorized chat history write.")
        conv_id = self._get_or_create_conversation(user_id, access_token)
        if not conv_id:
            return None
        try:
            client = self._user_client(access_token)
            resp = client.table("chat_messages").insert(
                {
                    "user_id": user_id,
                    "conversation_id": conv_id,
                    "role": role,
                    "content": content,
                    "sources_json": sources or [],
                    "chunks_json": retrieved_chunks or [],
                    "llm_error": llm_error,
                }
            ).execute()
            rows = _extract_attr(resp, "data") or []
            return rows[0]["id"] if rows else None
        except Exception as exc:
            if not _is_missing_relation_or_column(exc):
                logger.warning("Chat message insert warning: %s", type(exc).__name__)
            return None

    def update_chat_message_content(
        self,
        message_id: Any,
        user_id: str,
        content: str,
        llm_error: str | None = None,
        access_token: str | None = None,
    ) -> None:
        if not message_id or not is_valid_user_id(user_id):
            return
        try:
            client = self._user_client(access_token)
            client.table("chat_messages").update({"content": content, "llm_error": llm_error}).eq("id", message_id).eq("user_id", user_id).execute()
        except Exception:
            pass

    def load_chat_history(self, user_id: str, limit: int = 200, access_token: str | None = None) -> list[dict[str, Any]]:
        if not is_valid_user_id(user_id):
            return []
        try:
            client = self._user_client(access_token)
            resp = (
                client.table("chat_messages")
                .select("id, role, content, sources_json, chunks_json, llm_error, created_at")
                .eq("user_id", user_id)
                .order("created_at", desc=False)
                .limit(int(limit))
                .execute()
            )
            rows = _extract_attr(resp, "data") or []
            return [
                {
                    "id": r["id"],
                    "role": str(r["role"]),
                    "content": str(r["content"]),
                    "sources": r.get("sources_json") or [],
                    "retrieved_chunks": r.get("chunks_json") or [],
                    "llm_error": r.get("llm_error"),
                    "created_at": str(r.get("created_at") or ""),
                }
                for r in rows
            ]
        except Exception:
            return []

    def clear_chat_history(self, user_id: str, access_token: str | None = None) -> None:
        if not is_valid_user_id(user_id):
            return
        try:
            client = self._user_client(access_token)
            client.table("chat_messages").delete().eq("user_id", user_id).execute()
        except Exception:
            pass

    def record_evaluation_run(
        self,
        user_id: str,
        top_k: int,
        model_name: str,
        summary: dict[str, Any],
        access_token: str | None = None,
    ) -> None:
        if not is_valid_user_id(user_id):
            return
        try:
            client = self._user_client(access_token)
            client.table("evaluation_runs").insert(
                {
                    "user_id": user_id,
                    "top_k": int(top_k),
                    "model_name": str(model_name or ""),
                    "summary_json": summary,
                    "results_json": [],
                }
            ).execute()
        except Exception as exc:
            if not _is_missing_relation_or_column(exc):
                logger.warning("Evaluation run insert warning: %s", type(exc).__name__)

    def list_evaluation_runs(
        self,
        user_id: str,
        limit: int = 20,
        access_token: str | None = None,
    ) -> list[dict[str, Any]]:
        if not is_valid_user_id(user_id):
            return []
        try:
            client = self._user_client(access_token)
            resp = (
                client.table("evaluation_runs")
                .select("id, top_k, model_name, summary_json, created_at")
                .eq("user_id", user_id)
                .order("created_at", desc=True)
                .limit(int(limit))
                .execute()
            )
            rows = _extract_attr(resp, "data") or []
            return [
                {
                    "id": r.get("id"),
                    "top_k": int(r.get("top_k") or 0),
                    "model_name": str(r.get("model_name") or ""),
                    "summary": r.get("summary_json") if isinstance(r.get("summary_json"), dict) else {},
                    "created_at": str(r.get("created_at") or ""),
                }
                for r in rows
            ]
        except Exception as exc:
            if not _is_missing_relation_or_column(exc):
                logger.warning("Evaluation run read warning: %s", type(exc).__name__)
            return []
