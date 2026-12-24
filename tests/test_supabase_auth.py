"""Unit tests for SupabaseAuthService, client security guards & UUID workspace isolation.

Note: These tests use an in-memory fake Supabase SDK client so they run offline
deterministically. They do NOT replace live integration testing against your real
Supabase project.
"""

from __future__ import annotations

import base64
import json
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from config.settings import settings
from src.auth.auth_service import is_valid_user_id
from src.auth.supabase_auth_service import SupabaseAuthService
from src.auth.user_workspace import build_user_config, delete_user_workspace
from supabase_client import _looks_like_service_role_key

UUID_A = "11111111-1111-4111-8111-111111111111"
UUID_B = "22222222-2222-4222-8222-222222222222"


class _FakeQuery:
    def __init__(self, tables: dict[str, list[dict[str, Any]]], table_name: str, token: str | None) -> None:
        self._tables = tables
        self._table = table_name
        self._token = token
        self._op = "select"
        self._payload: Any = None
        self._filters: list[tuple[str, Any]] = []

    def select(self, *_args: Any, **_kwargs: Any) -> "_FakeQuery":
        self._op = "select"
        return self

    def insert(self, payload: dict[str, Any], **_kwargs: Any) -> "_FakeQuery":
        self._op = "insert"
        self._payload = payload
        return self

    def upsert(self, payload: dict[str, Any], **_kwargs: Any) -> "_FakeQuery":
        self._op = "upsert"
        self._payload = payload
        return self

    def update(self, payload: dict[str, Any]) -> "_FakeQuery":
        self._op = "update"
        self._payload = payload
        return self

    def delete(self) -> "_FakeQuery":
        self._op = "delete"
        return self

    def eq(self, col: str, val: Any) -> "_FakeQuery":
        self._filters.append((col, val))
        return self

    def order(self, *_args: Any, **_kwargs: Any) -> "_FakeQuery":
        return self

    def limit(self, *_args: Any, **_kwargs: Any) -> "_FakeQuery":
        return self

    def _matches(self, row: dict[str, Any]) -> bool:
        return all(row.get(k) == v for k, v in self._filters)

    def execute(self) -> SimpleNamespace:
        rows = self._tables.setdefault(self._table, [])
        if self._op == "select":
            return SimpleNamespace(data=[dict(r) for r in rows if self._matches(r)])
        if self._op == "insert":
            rec = dict(self._payload)
            rec.setdefault("id", f"{self._table}-{len(rows) + 1}")
            rows.append(rec)
            return SimpleNamespace(data=[dict(rec)])
        if self._op == "upsert":
            rec = dict(self._payload)
            rows.append(rec)
            return SimpleNamespace(data=[dict(rec)])
        if self._op == "update":
            updated = []
            for r in rows:
                if self._matches(r):
                    r.update(self._payload)
                    updated.append(dict(r))
            return SimpleNamespace(data=updated)
        if self._op == "delete":
            kept = [r for r in rows if not self._matches(r)]
            self._tables[self._table] = kept
            return SimpleNamespace(data=[])
        return SimpleNamespace(data=[])


class _FakeAuth:
    def __init__(self, state: dict[str, Any], token: str | None) -> None:
        self._state = state
        self._token = token

    def sign_up(self, params: dict[str, Any]) -> SimpleNamespace:
        email = params["email"]
        if email in self._state["users_by_email"]:
            # Mimic Supabase anti-enumeration duplicate response (empty identities)
            return SimpleNamespace(user=SimpleNamespace(id=UUID_A, identities=[]), session=None)
        uid = self._state["next_uids"].pop(0)
        meta = params.get("options", {}).get("data", {})
        user = SimpleNamespace(
            id=uid,
            email=email,
            user_metadata=meta,
            email_confirmed_at=None if self._state["require_confirm"] else "2026-12-23T00:00:00Z",
            identities=[{"id": uid}],
        )
        self._state["users_by_email"][email] = {"user": user, "password": params["password"]}
        if self._state["require_confirm"]:
            return SimpleNamespace(user=user, session=None)
        tok = f"tok-{uid}"
        ref = f"ref-{uid}"
        self._state["tokens"][tok] = user
        self._state["refresh"][ref] = user
        return SimpleNamespace(
            user=user,
            session=SimpleNamespace(access_token=tok, refresh_token=ref, expires_at=time.time() + 3600),
        )

    def sign_in_with_password(self, params: dict[str, Any]) -> SimpleNamespace:
        rec = self._state["users_by_email"].get(params["email"])
        if not rec or rec["password"] != params["password"]:
            raise RuntimeError("Invalid login credentials")
        user = rec["user"]
        if user.email_confirmed_at is None:
            raise RuntimeError("Email not confirmed")
        tok = f"tok-{user.id}-{len(self._state['tokens']) + 1}"
        ref = f"ref-{user.id}-{len(self._state['refresh']) + 1}"
        self._state["tokens"][tok] = user
        self._state["refresh"][ref] = user
        return SimpleNamespace(
            user=user,
            session=SimpleNamespace(access_token=tok, refresh_token=ref, expires_at=time.time() + 3600),
        )

    def get_user(self, token: str) -> SimpleNamespace:
        user = self._state["tokens"].get(token)
        if not user:
            raise RuntimeError("JWT expired")
        return SimpleNamespace(user=user)

    def refresh_session(self, refresh_token: str) -> SimpleNamespace:
        user = self._state["refresh"].get(refresh_token)
        if not user:
            raise RuntimeError("Refresh token not found")
        tok = f"tok-refreshed-{user.id}"
        self._state["tokens"][tok] = user
        return SimpleNamespace(
            user=user,
            session=SimpleNamespace(access_token=tok, refresh_token=refresh_token, expires_at=time.time() + 3600),
        )

    def sign_out(self) -> None:
        if self._token:
            self._state["tokens"].pop(self._token, None)
            self._state["signed_out_tokens"].append(self._token)

    def reset_password_for_email(self, email: str, _opts: dict[str, Any]) -> None:
        self._state["reset_emails"].append(email)

    def exchange_code_for_session(self, params: dict[str, Any]) -> SimpleNamespace:
        code = params.get("auth_code")
        user = self._state.get("recovery_codes", {}).pop(code, None)
        if not user:
            raise RuntimeError("Invalid auth code or PKCE code verifier")
        tok = f"rec-tok-{user.id}"
        ref = f"rec-ref-{user.id}"
        self._state["tokens"][tok] = user
        self._state["refresh"][ref] = user
        return SimpleNamespace(
            user=user,
            session=SimpleNamespace(access_token=tok, refresh_token=ref, expires_at=time.time() + 600),
        )

    def verify_otp(self, params: dict[str, Any]) -> SimpleNamespace:
        th = params.get("token_hash")
        if params.get("type") != "recovery":
            raise RuntimeError("Invalid OTP type")
        user = self._state.get("recovery_hashes", {}).pop(th, None)
        if not user:
            raise RuntimeError("otp_expired: Token has expired or is invalid")
        tok = f"otp-tok-{user.id}"
        ref = f"otp-ref-{user.id}"
        self._state["tokens"][tok] = user
        self._state["refresh"][ref] = user
        return SimpleNamespace(
            user=user,
            session=SimpleNamespace(access_token=tok, refresh_token=ref, expires_at=time.time() + 600),
        )

    def set_session(self, access_token: str, refresh_token: str) -> None:
        user = self._state["tokens"].get(access_token)
        if not user or refresh_token not in self._state["refresh"]:
            raise RuntimeError("Invalid or expired recovery session")
        self._token = access_token
        self._state["active_update_user"] = user

    def update_user(self, attrs: dict[str, Any]) -> SimpleNamespace:
        user = self._state.get("active_update_user")
        if not user:
            raise RuntimeError("JWT expired")
        if "password" in attrs:
            rec = self._state["users_by_email"][user.email]
            rec["password"] = attrs["password"]
        return SimpleNamespace(user=user)


class _FakeClient:
    def __init__(self, state: dict[str, Any], token: str | None) -> None:
        self._state = state
        self._token = token
        self.auth = _FakeAuth(state, token)
        self.postgrest = SimpleNamespace(auth=lambda _tok: None)

    def table(self, name: str) -> _FakeQuery:
        return _FakeQuery(self._state["tables"], name, self._token)


def _make_service(require_confirm: bool = False) -> tuple[SupabaseAuthService, dict[str, Any]]:
    state: dict[str, Any] = {
        "require_confirm": require_confirm,
        "next_uids": [UUID_A, UUID_B],
        "users_by_email": {},
        "tokens": {},
        "refresh": {},
        "signed_out_tokens": [],
        "reset_emails": [],
        "tokens_used_per_call": [],
        "tables": {},
    }

    def factory(tok: str | None) -> _FakeClient:
        state["tokens_used_per_call"].append(tok)
        return _FakeClient(state, tok)

    return SupabaseAuthService(client_factory=factory), state


def test_service_role_key_guard() -> None:
    payload = base64.urlsafe_b64encode(json.dumps({"role": "service_role"}).encode()).decode().rstrip("=")
    anon_payload = base64.urlsafe_b64encode(json.dumps({"role": "anon"}).encode()).decode().rstrip("=")
    assert _looks_like_service_role_key("sb_secret_abc123") is True
    assert _looks_like_service_role_key(f"hdr.{payload}.sig") is True
    assert _looks_like_service_role_key(f"hdr.{anon_payload}.sig") is False
    assert _looks_like_service_role_key("sb_publishable_xyz") is False


def test_register_email_confirmation_and_duplicate_handling() -> None:
    svc, state = _make_service(require_confirm=True)
    ok, msg, profile = svc.register_user(
        "Alice One", "alice@example.com", "StrongPass1", "StrongPass1",
        accepted_privacy_version="1.0.0", accepted_terms=True,
    )
    assert ok and profile is not None
    assert "confirm your address" in msg.lower()

    # Unverified login blocked clearly
    li_ok, li_msg, bundle, _ = svc.authenticate_user_session("alice@example.com", "StrongPass1")
    assert not li_ok and bundle is None
    assert "confirm your email" in li_msg.lower()

    # Duplicate email rejected
    dup_ok, dup_msg, _ = svc.register_user("Alice Two", "alice@example.com", "StrongPass1", "StrongPass1")
    assert not dup_ok and "already exists" in dup_msg.lower()

    # Once email confirmed, sign in succeeds and flushes pending policy acceptance!
    state["users_by_email"]["alice@example.com"]["user"].email_confirmed_at = "2026-12-23T01:00:00Z"
    ok2, _, bundle2, prof2 = svc.authenticate_user_session("alice@example.com", "StrongPass1")
    assert ok2 and bundle2 and prof2 and prof2.user_id == UUID_A
    accepts = svc.get_policy_acceptances(UUID_A, access_token=bundle2["access_token"])
    assert {r["policy_type"] for r in accepts} == {"privacy_policy", "terms_of_service"}


def test_login_token_refresh_logout_and_password_reset() -> None:
    svc, state = _make_service(require_confirm=False)
    svc.register_user("Bob User", "bob@example.com", "ValidPass1", "ValidPass1")

    # Wrong password
    bad_ok, bad_msg, _, _ = svc.authenticate_user_session("bob@example.com", "WrongPass9")
    assert not bad_ok and "invalid email address or password" in bad_msg.lower()

    ok, _, bundle, _ = svc.authenticate_user_session("bob@example.com", "ValidPass1")
    assert ok and bundle is not None

    # Expired access token automatically refreshes using refresh_token
    expired_bundle = dict(bundle, expires_at=time.time() - 120)
    prof, refreshed = svc.validate_session_bundle(expired_bundle)
    assert prof is not None and refreshed is not None
    assert refreshed["access_token"] != bundle["access_token"]

    # Password reset sends email with non-enumerating message
    r_ok, r_msg = svc.send_password_reset_email("bob@example.com")
    assert r_ok and "if an account exists" in r_msg.lower()
    assert state["reset_emails"] == ["bob@example.com"]

    # Logout invalidates token
    svc.revoke_session(refreshed["access_token"])
    assert refreshed["access_token"] in state["signed_out_tokens"]

    # Dead refresh token returns None cleanly
    dead_prof, dead_bundle = svc.validate_session_bundle({"access_token": "expired", "refresh_token": "bad", "expires_at": 0})
    assert dead_prof is None and dead_bundle is None


def test_two_user_isolation_uuid_workspaces_and_per_user_jwt() -> None:
    svc, state = _make_service(require_confirm=False)
    _, _, u1 = svc.register_user("User A", "a@example.com", "ValidPass1", "ValidPass1")
    _, _, u2 = svc.register_user("User B", "b@example.com", "ValidPass1", "ValidPass1")
    assert u1 and u2 and is_valid_user_id(u1.user_id) and is_valid_user_id(u2.user_id)

    _, _, b1, _ = svc.authenticate_user_session("a@example.com", "ValidPass1")
    _, _, b2, _ = svc.authenticate_user_session("b@example.com", "ValidPass1")
    assert b1 and b2 and b1["access_token"] != b2["access_token"]

    # Each profile update passes the respective user's own JWT (never shared!)
    state["tokens_used_per_call"].clear()
    ok_a, _, p_a = svc.update_profile(u1.user_id, "Alice Renamed", access_token=b1["access_token"])
    assert ok_a and p_a and p_a.full_name == "Alice Renamed"
    assert b1["access_token"] in state["tokens_used_per_call"]
    assert b2["access_token"] not in state["tokens_used_per_call"]

    # UUID workspace paths are strictly isolated & reject traversal
    assert not is_valid_user_id("../../etc/passwd")
    assert not is_valid_user_id("not-a-uuid")
    cfg_a = build_user_config(u1.user_id, settings)
    cfg_b = build_user_config(u2.user_id, settings)
    assert cfg_a.data_dir != cfg_b.data_dir
    try:
        (cfg_a.documents_dir / "a.txt").write_text("secret A", encoding="utf-8")
        assert not (cfg_b.documents_dir / "a.txt").exists()
    finally:
        delete_user_workspace(u1.user_id, settings)
        delete_user_workspace(u2.user_id, settings)

    # Delete account refuses fake frontend deletion in Supabase mode
    del_ok, del_msg = svc.delete_user_record(u1.user_id, "ValidPass1", access_token=b1["access_token"])
    assert not del_ok and "edge function" in del_msg.lower()


def test_password_recovery_pkce_otp_update_and_expiry() -> None:
    svc, state = _make_service(require_confirm=False)
    svc.register_user("Carol Reset", "carol@example.com", "OldPass123", "OldPass123")
    carol_user = state["users_by_email"]["carol@example.com"]["user"]

    # 1. Invalid/expired PKCE code & token_hash fail safely
    ok_bad_c, msg_bad_c, b_bad_c = svc.exchange_recovery_code("bogus-code")
    assert not ok_bad_c and b_bad_c is None and "expired" in msg_bad_c.lower()
    ok_bad_h, msg_bad_h, b_bad_h = svc.verify_recovery_token_hash("expired-hash")
    assert not ok_bad_h and b_bad_h is None and "expired" in msg_bad_h.lower()

    # 2. Valid PKCE code exchanges for one-time recovery session
    state["recovery_codes"] = {"valid-pkce-code": carol_user}
    ok_c, _, rec_bundle = svc.exchange_recovery_code("valid-pkce-code")
    assert ok_c and rec_bundle is not None and rec_bundle["user_id"] == UUID_A

    # Validation checks before updating password
    w_ok, w_msg = svc.update_password("weak", "weak", rec_bundle)
    assert not w_ok and "8" in w_msg
    m_ok, m_msg = svc.update_password("NewPass456", "Different456", rec_bundle)
    assert not m_ok and "match" in m_msg.lower()
    e_ok, e_msg = svc.update_password("NewPass456", "NewPass456", dict(rec_bundle, expires_at=time.time() - 30))
    assert not e_ok and "expired" in e_msg.lower()

    # Successful password update revokes recovery session and allows sign-in with new password
    u_ok, u_msg = svc.update_password("NewPass456", "NewPass456", rec_bundle)
    assert u_ok and "updated" in u_msg.lower()
    old_ok, _, _, _ = svc.authenticate_user_session("carol@example.com", "OldPass123")
    assert not old_ok
    new_ok, _, new_bundle, _ = svc.authenticate_user_session("carol@example.com", "NewPass456")
    assert new_ok and new_bundle is not None

    # 3. Valid token_hash recovery link also updates password end-to-end
    state["recovery_hashes"] = {"valid-otp-hash": carol_user}
    ok_h, _, otp_bundle = svc.verify_recovery_token_hash("valid-otp-hash")
    assert ok_h and otp_bundle is not None
    u_ok2, _ = svc.update_password("FinalPass789", "FinalPass789", otp_bundle)
    assert u_ok2
    final_ok, _, _, _ = svc.authenticate_user_session("carol@example.com", "FinalPass789")
    assert final_ok


def test_chat_support_and_eval_history_user_id_isolation() -> None:
    svc, state = _make_service(require_confirm=False)
    _, _, u1 = svc.register_user("User One", "one@example.com", "ValidPass1", "ValidPass1")
    _, _, u2 = svc.register_user("User Two", "two@example.com", "ValidPass1", "ValidPass1")
    assert u1 and u2
    _, _, b1, _ = svc.authenticate_user_session("one@example.com", "ValidPass1")
    _, _, b2, _ = svc.authenticate_user_session("two@example.com", "ValidPass1")
    assert b1 and b2

    # Chat persistence uses `user_id` strictly and isolates users
    msg_id = svc.append_chat_message(
        u1.user_id, "user", "Private question from User One", access_token=b1["access_token"]
    )
    assert msg_id is not None
    assert all("user_id" in r and "owner_id" not in r for r in state["tables"]["chat_conversations"])
    assert all("user_id" in r and "owner_id" not in r for r in state["tables"]["chat_messages"])
    assert len(svc.load_chat_history(u1.user_id, access_token=b1["access_token"])) == 1
    assert svc.load_chat_history(u2.user_id, access_token=b2["access_token"]) == []

    # Updating or clearing as User Two must not affect User One's messages
    svc.update_chat_message_content(msg_id, u2.user_id, "Tampered", access_token=b2["access_token"])
    svc.clear_chat_history(u2.user_id, access_token=b2["access_token"])
    hist1 = svc.load_chat_history(u1.user_id, access_token=b1["access_token"])
    assert len(hist1) == 1 and hist1[0]["content"] == "Private question from User One"

    # Evaluation run persistence uses `user_id` strictly and isolates users
    svc.record_evaluation_run(
        u1.user_id, 4, "llama3.2:3b", {"retrieval_hit_rate": 0.75}, access_token=b1["access_token"]
    )
    assert all("user_id" in r and "owner_id" not in r for r in state["tables"]["evaluation_runs"])
    runs1 = svc.list_evaluation_runs(u1.user_id, access_token=b1["access_token"])
    assert len(runs1) == 1 and runs1[0]["summary"]["retrieval_hit_rate"] == 0.75
    assert svc.list_evaluation_runs(u2.user_id, access_token=b2["access_token"]) == []

    # Support ticket persistence isolates users by `user_id`
    t_ok, _, ref = svc.create_support_ticket(
        "one@example.com", "Upload question", "Need help uploading a large PDF.",
        user_id=u1.user_id, access_token=b1["access_token"],
    )
    assert t_ok and ref and ref.startswith("NX-")
    assert len(svc.list_user_support_tickets(u1.user_id, access_token=b1["access_token"])) == 1
    assert svc.list_user_support_tickets(u2.user_id, access_token=b2["access_token"]) == []


def test_support_ticket_client_selection_and_returning_minimal() -> None:
    calls: list[tuple[str | None, str, dict[str, Any], dict[str, Any]]] = []

    class _RecordingQuery:
        def insert(self, payload: dict[str, Any], **kwargs: Any) -> "_RecordingQuery":
            calls[-1][2].update(payload)
            calls[-1][3].update(kwargs)
            return self

        def execute(self) -> SimpleNamespace:
            return SimpleNamespace(data=[])

    class _RecordingClient:
        def __init__(self, tok: str | None) -> None:
            self._tok = tok

        def table(self, name: str) -> _RecordingQuery:
            calls.append((self._tok, name, {}, {}))
            return _RecordingQuery()

    svc = SupabaseAuthService(client_factory=_RecordingClient, token_provider=lambda: None)

    # 1. Authenticated user_id WITHOUT access token -> MUST block, NEVER use anon client!
    ok_no_tok, msg_no_tok, ref_no_tok = svc.create_support_ticket(
        "user@example.com", "Help needed", "Cannot upload document safely.", user_id=UUID_A
    )
    assert not ok_no_tok and ref_no_tok is None
    assert "session has expired" in msg_no_tok.lower()
    assert calls == []

    # 2. Invalid non-empty user_id -> MUST block, NEVER fall back to anon client!
    ok_bad_uid, msg_bad_uid, ref_bad_uid = svc.create_support_ticket(
        "user@example.com", "Help needed", "Cannot upload document safely.", user_id="not-a-uuid"
    )
    assert not ok_bad_uid and ref_bad_uid is None
    assert "unauthorized" in msg_bad_uid.lower()
    assert calls == []

    # 3. Authenticated user WITH valid token -> uses authenticated client & returning="minimal"
    ok_auth, _, ref_auth = svc.create_support_ticket(
        "user@example.com", "Help needed", "Cannot upload document safely.",
        user_id=UUID_A, access_token="user-jwt-token",
    )
    assert ok_auth and ref_auth and ref_auth.startswith("NX-")
    assert len(calls) == 1
    assert calls[0][0] == "user-jwt-token"
    assert calls[0][1] == "support_tickets"
    assert calls[0][2]["user_id"] == UUID_A
    assert calls[0][3].get("returning") == "minimal"

    # 4. Anonymous pre-login submission (user_id=None) -> uses anon client, user_id=None, returning="minimal"
    calls.clear()
    ok_anon, _, ref_anon = svc.create_support_ticket(
        "visitor@example.com", "Pre-login question", "Asking before creating an account.", user_id=None
    )
    assert ok_anon and ref_anon and ref_anon.startswith("NX-")
    assert len(calls) == 1
    assert calls[0][0] is None
    assert calls[0][2]["user_id"] is None
    assert calls[0][3].get("returning") == "minimal"


@pytest.mark.parametrize(
    ("code", "message", "details", "hint", "expected_substr"),
    [
        ("42501", 'new row violates row-level security policy for table "support_tickets"', "Failing row contains (email=secret@example.com)", "Check RLS policy", "permission rules"),
        ("23503", 'insert or update on table "support_tickets" violates foreign key constraint', "Key (user_id) is not present in table profiles", None, "user profile"),
        ("23514", 'new row for relation "support_tickets" violates check constraint', "Failing check constraint on subject", None, "validation rules"),
        ("23502", 'null value in column "subject" violates not-null constraint', None, None, "required support ticket field"),
        ("23505", 'duplicate key value violates unique constraint "support_tickets_ticket_ref_key"', "Key (ticket_ref) already exists", None, "duplicate support ticket"),
        ("PGRST301", "JWT expired", None, None, "session has expired"),
        ("PGRST205", "Could not find the table 'public.support_tickets' in the schema cache", None, None, "has not been created"),
        ("XX000", "internal database failure", "password=my-db-pass Bearer " + ".".join(["eyJ" + "a" * 12, "b" * 12, "sig"]), None, "could not save your support ticket right now"),
    ],
)
def test_support_ticket_pg_error_classification_and_safe_logging(
    caplog: pytest.LogCaptureFixture,
    code: str,
    message: str,
    details: str | None,
    hint: str | None,
    expected_substr: str,
) -> None:
    import logging
    from postgrest.exceptions import APIError

    class _FailingQuery:
        def insert(self, *_args: Any, **_kwargs: Any) -> "_FailingQuery":
            return self

        def execute(self) -> Any:
            raise APIError({"code": code, "message": message, "details": details, "hint": hint})

    class _FailingClient:
        def table(self, _name: str) -> _FailingQuery:
            return _FailingQuery()

    svc = SupabaseAuthService(client_factory=lambda _tok: _FailingClient())
    with caplog.at_level(logging.WARNING, logger="nexadocs.supabase_auth"):
        ok, err_msg, ref = svc.create_support_ticket(
            "alice@example.com",
            "Support subject",
            "This is a detailed support message body.",
            user_id=UUID_A,
            access_token="tok-abc",
        )

    assert not ok and ref is None
    assert expected_substr in err_msg.lower()
    assert "authentication request failed" not in err_msg.lower()
    assert f"code={code}" in caplog.text
    assert "APIError" in caplog.text
    # Ensure secrets, emails, tokens, and user message bodies are NEVER logged
    assert "alice@example.com" not in caplog.text
    assert "secret@example.com" not in caplog.text
    assert "my-db-pass" not in caplog.text
    assert "eyJ" + "a" * 12 not in caplog.text
    assert "tok-abc" not in caplog.text
    assert "This is a detailed support message body." not in caplog.text
    if hint:
        assert f"hint={hint}" in caplog.text
