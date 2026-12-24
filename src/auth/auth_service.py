"""Secure SQLite-backed authentication, sessions, profiles, onboarding & chat persistence.

Uses Python standard library crypto only (`hashlib.scrypt`, `secrets`, `hmac`) with zero
external dependencies. Raw passwords and raw session tokens are never stored.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from config.settings import settings

_EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")
_USER_ID_RE = re.compile(r"^usr_[a-f0-9]{16}$")
_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    re.IGNORECASE,
)

_SCRYPT_N = 16384
_SCRYPT_R = 8
_SCRYPT_P = 1
_SCRYPT_DKLEN = 32

DEFAULT_SESSION_TTL_HOURS = int(os.getenv("SESSION_TTL_HOURS", "12"))
REMEMBER_SESSION_TTL_HOURS = int(os.getenv("REMEMBER_SESSION_TTL_HOURS", str(24 * 7)))
LOGIN_MAX_ATTEMPTS = int(os.getenv("LOGIN_MAX_ATTEMPTS", "5"))
LOGIN_LOCKOUT_SECONDS = int(os.getenv("LOGIN_LOCKOUT_MINUTES", "15")) * 60
TICKET_RATE_LIMIT_PER_HOUR = 5


@dataclass
class UserProfile:
    """Authenticated user account snapshot (never includes password hash)."""

    user_id: str
    full_name: str
    email: str
    created_at: str
    onboarding_completed: bool
    theme_preference: str
    pref_top_k: int
    pref_min_score: float
    pref_chunk_size: int
    pref_chunk_overlap: int

    @property
    def initials(self) -> str:
        parts = [p for p in self.full_name.strip().split() if p]
        if not parts:
            return self.email[:2].upper() if self.email else "U"
        if len(parts) == 1:
            return parts[0][:2].upper()
        return (parts[0][0] + parts[-1][0]).upper()


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=_SCRYPT_DKLEN,
    )
    return (
        f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}$"
        f"{base64.b64encode(salt).decode('ascii')}$"
        f"{base64.b64encode(dk).decode('ascii')}"
    )


def _verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, n_s, r_s, p_s, salt_b64, hash_b64 = stored_hash.split("$", 5)
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(hash_b64.encode("ascii"))
        computed = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(expected),
        )
        return hmac.compare_digest(computed, expected)
    except Exception:
        return False


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def validate_email(email: str) -> tuple[bool, str]:
    cleaned = (email or "").strip().lower()
    if not cleaned:
        return False, "Please enter an email address."
    if not _EMAIL_RE.match(cleaned) or len(cleaned) > 254:
        return False, "Please enter a valid email address."
    return True, cleaned


def validate_password_strength(password: str) -> tuple[bool, str]:
    if not password or len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if not re.search(r"[A-Z]", password):
        return False, "Password must include at least one uppercase letter."
    if not re.search(r"[a-z]", password):
        return False, "Password must include at least one lowercase letter."
    if not re.search(r"[0-9]", password):
        return False, "Password must include at least one number."
    return True, ""


def is_valid_user_id(user_id: str) -> bool:
    """Validate either legacy local IDs (`usr_...`) or canonical Supabase Auth UUIDs."""
    cleaned = (user_id or "").strip()
    return bool(cleaned and (_USER_ID_RE.match(cleaned) or _UUID_RE.match(cleaned)))


class AuthService:
    """Thread-safe SQLite authentication, session, preference & chat history store."""

    def __init__(self, db_path: Path | None = None) -> None:
        default_path = Path(
            os.getenv("DOCURAG_DB_PATH", str(settings.processed_dir / "docurag_auth.db"))
        )
        self.db_path = Path(db_path) if db_path is not None else default_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                f"""
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    email TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    onboarding_completed INTEGER NOT NULL DEFAULT 0,
                    theme_preference TEXT NOT NULL DEFAULT 'dark',
                    pref_top_k INTEGER NOT NULL DEFAULT {int(settings.top_k)},
                    pref_min_score REAL NOT NULL DEFAULT {float(settings.min_similarity_score)},
                    pref_chunk_size INTEGER NOT NULL DEFAULT {int(settings.chunk_size)},
                    pref_chunk_overlap INTEGER NOT NULL DEFAULT {int(settings.chunk_overlap)}
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

                CREATE TABLE IF NOT EXISTS chat_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    sources_json TEXT NOT NULL DEFAULT '[]',
                    chunks_json TEXT NOT NULL DEFAULT '[]',
                    llm_error TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_chat_user ON chat_messages(user_id, id);

                CREATE TABLE IF NOT EXISTS policy_acceptances (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    policy_type TEXT NOT NULL,
                    policy_version TEXT NOT NULL,
                    accepted_at TEXT NOT NULL,
                    UNIQUE (user_id, policy_type, policy_version),
                    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS support_tickets (
                    ticket_ref TEXT PRIMARY KEY,
                    user_id TEXT,
                    email TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    message TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'open',
                    created_ts REAL NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE SET NULL
                );
                CREATE INDEX IF NOT EXISTS idx_tickets_user ON support_tickets(user_id, created_ts DESC);
                CREATE INDEX IF NOT EXISTS idx_tickets_email_ts ON support_tickets(email, created_ts DESC);

                CREATE TABLE IF NOT EXISTS auth_attempts (
                    bucket_key TEXT PRIMARY KEY,
                    failed_count INTEGER NOT NULL DEFAULT 0,
                    locked_until REAL NOT NULL DEFAULT 0,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS security_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_type TEXT NOT NULL,
                    actor_ref TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS account_deletion_audit (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor_hash TEXT NOT NULL,
                    status TEXT NOT NULL,
                    details TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS evaluation_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id TEXT NOT NULL,
                    top_k INTEGER NOT NULL,
                    model_name TEXT,
                    summary_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_eval_runs_user ON evaluation_runs(user_id, id DESC);
                """
            )

    def _actor_hash(self, identifier: str) -> str:
        return hashlib.sha256((identifier or "anonymous").encode("utf-8")).hexdigest()[:16]

    def record_security_event(self, event_type: str, actor_identifier: str, outcome: str) -> None:
        """Log minimal security event metadata (NEVER passwords, tokens, document text, or keys)."""
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO security_events (event_type, actor_ref, outcome, created_at) VALUES (?, ?, ?, ?)",
                (event_type[:64], self._actor_hash(actor_identifier), outcome[:64], _utc_now_iso()),
            )

    def log_deletion_audit(self, user_id: str, status: str, details: str = "") -> None:
        """Record minimal non-PII account deletion audit trail."""
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO account_deletion_audit (actor_hash, status, details, created_at) VALUES (?, ?, ?, ?)",
                (self._actor_hash(user_id), status[:32], details[:240], _utc_now_iso()),
            )

    def _row_to_profile(self, row: sqlite3.Row) -> UserProfile:
        return UserProfile(
            user_id=str(row["user_id"]),
            full_name=str(row["full_name"]),
            email=str(row["email"]),
            created_at=str(row["created_at"]),
            onboarding_completed=bool(row["onboarding_completed"]),
            theme_preference="light" if row["theme_preference"] == "light" else "dark",
            pref_top_k=int(row["pref_top_k"]),
            pref_min_score=float(row["pref_min_score"]),
            pref_chunk_size=int(row["pref_chunk_size"]),
            pref_chunk_overlap=int(row["pref_chunk_overlap"]),
        )

    # ------------------------------------------------------------------
    # Registration, Sign In, Sessions & Sign Out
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

        user_id = f"usr_{secrets.token_hex(8)}"
        pw_hash = _hash_password(password)
        created_at = _utc_now_iso()

        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT INTO users (user_id, full_name, email, password_hash, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (user_id, name, norm_email, pw_hash, created_at),
                )
                if accepted_privacy_version:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO policy_acceptances (user_id, policy_type, policy_version, accepted_at)
                        VALUES (?, 'privacy_policy', ?, ?)
                        """,
                        (user_id, str(accepted_privacy_version)[:32], created_at),
                    )
                if accepted_terms:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO policy_acceptances (user_id, policy_type, policy_version, accepted_at)
                        VALUES (?, 'terms_of_service', ?, ?)
                        """,
                        (user_id, str(accepted_privacy_version or "1.0.0")[:32], created_at),
                    )
                row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
            self.record_security_event("account_register", user_id, "success")
            return True, "Account created successfully. Please sign in to continue.", self._row_to_profile(row)
        except sqlite3.IntegrityError:
            self.record_security_event("account_register", norm_email, "duplicate_rejected")
            return False, "An account with this email address already exists.", None

    def get_policy_acceptances(self, user_id: str) -> list[dict[str, str]]:
        if not is_valid_user_id(user_id):
            return []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT policy_type, policy_version, accepted_at FROM policy_acceptances WHERE user_id = ? ORDER BY accepted_at DESC",
                (user_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def _record_login_failure(self, bucket_key: str) -> int:
        now_ts = time.time()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT failed_count FROM auth_attempts WHERE bucket_key = ?", (bucket_key,)
            ).fetchone()
            count = int(row["failed_count"]) + 1 if row else 1
            locked_until = now_ts + LOGIN_LOCKOUT_SECONDS if count >= LOGIN_MAX_ATTEMPTS else 0.0
            conn.execute(
                """
                INSERT INTO auth_attempts (bucket_key, failed_count, locked_until, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(bucket_key) DO UPDATE SET
                    failed_count = excluded.failed_count,
                    locked_until = excluded.locked_until,
                    updated_at = excluded.updated_at
                """,
                (bucket_key, count, locked_until, now_ts),
            )
        return count

    def _check_login_locked(self, bucket_key: str) -> tuple[bool, int]:
        now_ts = time.time()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT locked_until FROM auth_attempts WHERE bucket_key = ?", (bucket_key,)
            ).fetchone()
            if row and float(row["locked_until"]) > now_ts:
                return True, max(1, int((float(row["locked_until"]) - now_ts + 59) // 60))
        return False, 0

    def authenticate_user(
        self,
        email: str,
        password: str,
        remember: bool = False,
    ) -> tuple[bool, str, str | None, UserProfile | None]:
        ok_email, norm_email = validate_email(email)
        if not ok_email or not password:
            return False, "Invalid email address or password.", None, None

        bucket_key = self._actor_hash(f"login:{norm_email}")
        locked, mins_left = self._check_login_locked(bucket_key)
        if locked:
            self.record_security_event("login_attempt", norm_email, "rate_limited")
            return False, f"Too many failed attempts. Please wait {mins_left} minute(s) before trying again.", None, None

        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE email = ?", (norm_email,)).fetchone()
            if row is None or not _verify_password(password, str(row["password_hash"])):
                attempts = self._record_login_failure(bucket_key)
                self.record_security_event("login_attempt", norm_email, "invalid_credentials")
                if attempts >= LOGIN_MAX_ATTEMPTS:
                    return False, f"Too many failed attempts. Account sign-in paused for {LOGIN_LOCKOUT_SECONDS // 60} minute(s).", None, None
                return False, "Invalid email address or password.", None, None

            # Reset failed attempts and opportunistically purge expired sessions
            now_ts = time.time()
            conn.execute("DELETE FROM auth_attempts WHERE bucket_key = ?", (bucket_key,))
            conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now_ts,))

            raw_token = secrets.token_urlsafe(32)
            ttl_hours = REMEMBER_SESSION_TTL_HOURS if remember else DEFAULT_SESSION_TTL_HOURS
            expires_at = now_ts + (ttl_hours * 3600)
            conn.execute(
                "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                (_hash_token(raw_token), row["user_id"], _utc_now_iso(), expires_at),
            )
            profile = self._row_to_profile(row)

        self.record_security_event("login_attempt", profile.user_id, "success")
        return True, "Signed in successfully.", raw_token, profile

    def validate_session(self, raw_token: str | None) -> UserProfile | None:
        if not raw_token:
            return None
        token_hash = _hash_token(raw_token)
        now_ts = time.time()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT u.*, s.expires_at
                FROM sessions s
                JOIN users u ON u.user_id = s.user_id
                WHERE s.token_hash = ?
                """,
                (token_hash,),
            ).fetchone()
            if row is None:
                return None
            if float(row["expires_at"]) <= now_ts:
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
                return None
            return self._row_to_profile(row)

    def revoke_session(self, raw_token: str | None) -> None:
        if not raw_token:
            return
        with self._connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash_token(raw_token),))

    # ------------------------------------------------------------------
    # Profile, Onboarding, Preferences & Account Deletion
    # ------------------------------------------------------------------
    def get_user(self, user_id: str) -> UserProfile | None:
        if not is_valid_user_id(user_id):
            return None
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return self._row_to_profile(row) if row is not None else None

    def update_profile(self, user_id: str, full_name: str) -> tuple[bool, str, UserProfile | None]:
        if not is_valid_user_id(user_id):
            return False, "Unauthorized account request.", None
        name = (full_name or "").strip()
        if len(name) < 2 or len(name) > 100:
            return False, "Full name must be between 2 and 100 characters.", None
        with self._connect() as conn:
            cur = conn.execute("UPDATE users SET full_name = ? WHERE user_id = ?", (name, user_id))
            if cur.rowcount == 0:
                return False, "Account not found.", None
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return True, "Profile updated.", self._row_to_profile(row)

    def set_onboarding_completed(self, user_id: str, completed: bool = True) -> None:
        if not is_valid_user_id(user_id):
            return
        with self._connect() as conn:
            conn.execute(
                "UPDATE users SET onboarding_completed = ? WHERE user_id = ?",
                (1 if completed else 0, user_id),
            )

    def set_theme_preference(self, user_id: str, theme: str) -> None:
        if not is_valid_user_id(user_id):
            return
        mode = "light" if theme == "light" else "dark"
        with self._connect() as conn:
            conn.execute("UPDATE users SET theme_preference = ? WHERE user_id = ?", (mode, user_id))

    def update_user_preferences(
        self,
        user_id: str,
        top_k: int,
        min_score: float,
        chunk_size: int,
        chunk_overlap: int,
    ) -> tuple[bool, str]:
        if not is_valid_user_id(user_id):
            return False, "Unauthorized account request."
        if chunk_overlap >= chunk_size:
            return False, "Chunk overlap must be smaller than chunk size."
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE users
                SET pref_top_k = ?, pref_min_score = ?, pref_chunk_size = ?, pref_chunk_overlap = ?
                WHERE user_id = ?
                """,
                (int(top_k), float(min_score), int(chunk_size), int(chunk_overlap), user_id),
            )
        return True, "Preferences saved."

    def verify_user_password(self, user_id: str, password: str) -> bool:
        if not is_valid_user_id(user_id) or not password:
            return False
        with self._connect() as conn:
            row = conn.execute("SELECT password_hash FROM users WHERE user_id = ?", (user_id,)).fetchone()
        if row is None:
            return False
        return _verify_password(password, str(row["password_hash"]))

    def delete_user_record(self, user_id: str, password: str) -> tuple[bool, str]:
        """Verify identity, record non-PII deletion audit, and cascade-delete user data."""
        if not is_valid_user_id(user_id):
            return False, "Unauthorized account request."
        if not self.verify_user_password(user_id, password):
            self.record_security_event("account_delete", user_id, "invalid_password")
            return False, "Incorrect password. Account deletion cancelled."
        with self._connect() as conn:
            conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
            cur = conn.execute("DELETE FROM users WHERE user_id = ?", (user_id,))
            if cur.rowcount == 0:
                return False, "Account not found."
        self.log_deletion_audit(user_id, "completed", "Database records and active sessions removed.")
        return True, "Account and associated personal data deleted permanently."

    # ------------------------------------------------------------------
    # Support Tickets (with validation, honeypot spam block & rate limit)
    # ------------------------------------------------------------------
    def create_support_ticket(
        self,
        email: str,
        subject: str,
        message: str,
        *,
        user_id: str | None = None,
        honeypot: str = "",
    ) -> tuple[bool, str, str | None]:
        if (honeypot or "").strip():
            self.record_security_event("support_ticket", email or "bot", "honeypot_blocked")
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

        safe_uid = user_id if (user_id and is_valid_user_id(user_id)) else None
        now_ts = time.time()
        with self._connect() as conn:
            recent = conn.execute(
                "SELECT COUNT(*) AS cnt FROM support_tickets WHERE email = ? AND created_ts >= ?",
                (norm_email, now_ts - 3600),
            ).fetchone()
            if recent and int(recent["cnt"]) >= TICKET_RATE_LIMIT_PER_HOUR:
                self.record_security_event("support_ticket", norm_email, "rate_limited")
                return False, "Too many support requests from this email. Please wait an hour before submitting again.", None

            date_tag = datetime.now(timezone.utc).strftime("%Y%m%d")
            ticket_ref = f"NX-{date_tag}-{secrets.token_hex(3).upper()}"
            conn.execute(
                """
                INSERT INTO support_tickets (ticket_ref, user_id, email, subject, message, status, created_ts, created_at)
                VALUES (?, ?, ?, ?, ?, 'open', ?, ?)
                """,
                (ticket_ref, safe_uid, norm_email, clean_subj, clean_msg, now_ts, _utc_now_iso()),
            )
        self.record_security_event("support_ticket", safe_uid or norm_email, "created")
        return True, f"Support request saved. Reference: {ticket_ref}", ticket_ref

    def list_user_support_tickets(self, user_id: str) -> list[dict[str, Any]]:
        if not is_valid_user_id(user_id):
            return []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT ticket_ref, subject, status, created_at FROM support_tickets WHERE user_id = ? ORDER BY created_ts DESC LIMIT 25",
                (user_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Per-User Evaluation Run History (metadata indexed by user_id)
    # ------------------------------------------------------------------
    def record_evaluation_run(self, user_id: str, top_k: int, model_name: str, summary: dict[str, Any]) -> None:
        if not is_valid_user_id(user_id):
            return
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO evaluation_runs (user_id, top_k, model_name, summary_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, int(top_k), str(model_name or ""), json.dumps(summary), _utc_now_iso()),
            )

    def list_evaluation_runs(self, user_id: str, limit: int = 20) -> list[dict[str, Any]]:
        if not is_valid_user_id(user_id):
            return []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, top_k, model_name, summary_json, created_at FROM evaluation_runs WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                (user_id, int(limit)),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for r in rows:
            try:
                summ = json.loads(r["summary_json"] or "{}")
            except json.JSONDecodeError:
                summ = {}
            out.append({"id": int(r["id"]), "top_k": int(r["top_k"]), "model_name": r["model_name"], "summary": summ, "created_at": r["created_at"]})
        return out

    # ------------------------------------------------------------------
    # Per-User Persistent Chat History
    # ------------------------------------------------------------------
    def append_chat_message(
        self,
        user_id: str,
        role: str,
        content: str,
        sources: list[dict[str, Any]] | None = None,
        retrieved_chunks: list[dict[str, Any]] | None = None,
        llm_error: str | None = None,
    ) -> int:
        if not is_valid_user_id(user_id):
            raise PermissionError("Unauthorized chat history write.")
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO chat_messages (user_id, role, content, sources_json, chunks_json, llm_error, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    role,
                    content,
                    json.dumps(sources or [], ensure_ascii=False),
                    json.dumps(retrieved_chunks or [], ensure_ascii=False),
                    llm_error,
                    _utc_now_iso(),
                ),
            )
            return int(cur.lastrowid)

    def update_chat_message_content(self, message_id: int, user_id: str, content: str, llm_error: str | None = None) -> None:
        if not is_valid_user_id(user_id):
            return
        with self._connect() as conn:
            conn.execute(
                "UPDATE chat_messages SET content = ?, llm_error = ? WHERE id = ? AND user_id = ?",
                (content, llm_error, int(message_id), user_id),
            )

    def load_chat_history(self, user_id: str, limit: int = 200) -> list[dict[str, Any]]:
        if not is_valid_user_id(user_id):
            return []
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM chat_messages WHERE user_id = ? ORDER BY id ASC LIMIT ?",
                (user_id, int(limit)),
            ).fetchall()
        out: list[dict[str, Any]] = []
        for row in rows:
            try:
                sources = json.loads(row["sources_json"] or "[]")
            except json.JSONDecodeError:
                sources = []
            try:
                chunks = json.loads(row["chunks_json"] or "[]")
            except json.JSONDecodeError:
                chunks = []
            out.append(
                {
                    "id": int(row["id"]),
                    "role": str(row["role"]),
                    "content": str(row["content"]),
                    "sources": sources,
                    "retrieved_chunks": chunks,
                    "llm_error": row["llm_error"],
                    "created_at": str(row["created_at"]),
                }
            )
        return out

    def clear_chat_history(self, user_id: str) -> None:
        if not is_valid_user_id(user_id):
            return
        with self._connect() as conn:
            conn.execute("DELETE FROM chat_messages WHERE user_id = ?", (user_id,))
