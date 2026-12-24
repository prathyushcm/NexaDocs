"""Automated tests for authentication, scrypt hashing, sessions, multi-user isolation & deletion."""

from __future__ import annotations

from pathlib import Path

import pytest

from config.settings import AppConfig
from src.auth.auth_service import AuthService
from src.auth.user_workspace import build_user_config, delete_user_workspace, get_user_workspace_root


def _cfg(tmp_path: Path) -> AppConfig:
    return AppConfig(
        base_dir=tmp_path,
        data_dir=tmp_path / "data",
        documents_dir=tmp_path / "data" / "documents",
        processed_dir=tmp_path / "data" / "processed",
        evaluation_dir=tmp_path / "data" / "evaluation",
        vector_db_dir=tmp_path / "vector_db",
        sample_data_dir=tmp_path / "sample_data",
    )


def test_registration_validation_and_hashing(tmp_path: Path) -> None:
    svc = AuthService(db_path=tmp_path / "auth.db")

    # Bad email
    ok, msg, _ = svc.register_user("Alice Smith", "not-an-email", "StrongPass1", "StrongPass1")
    assert not ok

    # Weak password
    ok, msg, _ = svc.register_user("Alice Smith", "alice@example.com", "weak", "weak")
    assert not ok

    # Mismatch
    ok, msg, _ = svc.register_user("Alice Smith", "alice@example.com", "StrongPass1", "Different1")
    assert not ok

    # Valid registration
    ok, msg, profile = svc.register_user("Alice Smith", "ALICE@Example.com", "StrongPass1", "StrongPass1")
    assert ok and profile is not None
    assert profile.email == "alice@example.com"
    assert profile.initials == "AS"
    assert profile.onboarding_completed is False

    # Password is never stored in plaintext
    with svc._connect() as conn:
        raw_hash = conn.execute("SELECT password_hash FROM users WHERE user_id = ?", (profile.user_id,)).fetchone()[0]
    assert "StrongPass1" not in raw_hash
    assert raw_hash.startswith("scrypt$")

    # Duplicate email prevented
    ok_dup, msg_dup, _ = svc.register_user("Alice Two", "alice@example.com", "StrongPass1", "StrongPass1")
    assert not ok_dup
    assert "already exists" in msg_dup.lower()


def test_signin_session_signout_and_onboarding(tmp_path: Path) -> None:
    svc = AuthService(db_path=tmp_path / "auth.db")
    _, _, user = svc.register_user("Bob Lee", "bob@example.com", "SecretPass9", "SecretPass9")
    assert user is not None

    # Wrong password rejected
    ok_bad, _, tok_bad, _ = svc.authenticate_user("bob@example.com", "WrongPass9")
    assert not ok_bad and tok_bad is None

    # Valid sign-in
    ok, _, token, signed = svc.authenticate_user("bob@example.com", "SecretPass9", remember=True)
    assert ok and token and signed is not None
    assert svc.validate_session(token).user_id == user.user_id

    # Raw token not stored in DB
    with svc._connect() as conn:
        row = conn.execute("SELECT token_hash FROM sessions").fetchone()
    assert row[0] != token

    # Onboarding & profile update persist
    svc.set_onboarding_completed(user.user_id, True)
    ok_p, _, updated = svc.update_profile(user.user_id, "Robert Lee")
    assert ok_p and updated is not None
    assert updated.full_name == "Robert Lee"
    assert updated.initials == "RL"
    assert updated.onboarding_completed is True

    # Sign out invalidates token immediately
    svc.revoke_session(token)
    assert svc.validate_session(token) is None


def test_multi_user_data_isolation_and_path_safety(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    svc = AuthService(db_path=tmp_path / "auth.db")
    _, _, alice = svc.register_user("Alice One", "alice@example.com", "AlicePass1", "AlicePass1")
    _, _, bob = svc.register_user("Bob Two", "bob@example.com", "BobPass123", "BobPass123")
    assert alice and bob

    # Chat histories strictly isolated
    svc.append_chat_message(alice.user_id, "user", "Alice secret question")
    svc.append_chat_message(bob.user_id, "user", "Bob private question")
    assert [m["content"] for m in svc.load_chat_history(alice.user_id)] == ["Alice secret question"]
    assert [m["content"] for m in svc.load_chat_history(bob.user_id)] == ["Bob private question"]

    # Workspaces strictly isolated on disk
    a_cfg = build_user_config(alice.user_id, cfg)
    b_cfg = build_user_config(bob.user_id, cfg)
    assert a_cfg.documents_dir != b_cfg.documents_dir
    assert a_cfg.faiss_index_file != b_cfg.faiss_index_file
    assert a_cfg.registry_file != b_cfg.registry_file

    # Path traversal blocked
    with pytest.raises(PermissionError):
        get_user_workspace_root("../../etc", cfg)


def test_account_deletion_requires_password_and_cleans_workspace(tmp_path: Path) -> None:
    cfg = _cfg(tmp_path)
    svc = AuthService(db_path=tmp_path / "auth.db")
    _, _, alice = svc.register_user("Alice Del", "del@example.com", "DeleteMe12", "DeleteMe12")
    assert alice is not None
    _, _, token, _ = svc.authenticate_user("del@example.com", "DeleteMe12")
    svc.append_chat_message(alice.user_id, "user", "Private note")

    a_cfg = build_user_config(alice.user_id, cfg)
    sample_file = a_cfg.documents_dir / "private.txt"
    sample_file.write_text("confidential", encoding="utf-8")

    # Wrong password refuses deletion
    ok_wrong, _ = svc.delete_user_record(alice.user_id, "WrongPass12")
    assert not ok_wrong
    assert svc.validate_session(token) is not None

    # Correct password deletes account, session, chat & workspace
    ok_del, _ = svc.delete_user_record(alice.user_id, "DeleteMe12")
    assert ok_del
    delete_user_workspace(alice.user_id, cfg)

    assert svc.validate_session(token) is None
    assert svc.get_user(alice.user_id) is None
    assert svc.load_chat_history(alice.user_id) == []
    assert not a_cfg.data_dir.exists()
