"""Targeted tests for support email delivery, redirect URL safety, and UX/tour hygiene."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from src.auth.supabase_auth_service import SupabaseAuthService
from src.utils import email_service

ROOT = Path(__file__).resolve().parent.parent


def test_support_email_rejects_placeholders_and_accepts_real(monkeypatch: pytest.MonkeyPatch) -> None:
    for placeholder in ("", "[support@example.com]", "support@example.com", "not-an-email"):
        monkeypatch.setattr(email_service, "read_config_value", lambda k, d="", _v=placeholder: _v if k == "SUPPORT_EMAIL" else d)
        assert email_service.get_support_email() == ""

    monkeypatch.setattr(email_service, "read_config_value", lambda k, d="": "real-owner@mydomain.org" if k == "SUPPORT_EMAIL" else d)
    assert email_service.get_support_email() == "real-owner@mydomain.org"


def test_send_support_email_uses_exact_recipient_and_reports_honestly(monkeypatch: pytest.MonkeyPatch) -> None:
    # 1. Missing SUPPORT_EMAIL -> not_configured (never fakes sent!)
    monkeypatch.setattr(email_service, "get_support_email", lambda: "")
    ok, code, msg = email_service.send_support_email(
        ticket_ref="NX-1", sender_email="u@test.org", subject="Help", message="Need help with PDF."
    )
    assert not ok and code == "not_configured" and "no email was sent" in msg.lower()

    # 2. SUPPORT_EMAIL set, SMTP missing -> smtp_not_configured (never fakes sent!)
    monkeypatch.setattr(email_service, "get_support_email", lambda: "help@nexadocs.org")
    monkeypatch.setattr(email_service, "get_smtp_config", lambda: None)
    ok2, code2, msg2 = email_service.send_support_email(
        ticket_ref="NX-2", sender_email="u@test.org", subject="Help", message="Need help with PDF."
    )
    assert not ok2 and code2 == "smtp_not_configured" and "help@nexadocs.org" in msg2

    # 3. SMTP configured -> sends strictly to get_support_email() & strips CRLF header injection
    sent_messages = []

    class _FakeSMTP:
        def __init__(self, *_a, **_kw) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def ehlo(self):
            pass

        def starttls(self):
            pass

        def login(self, *_a):
            pass

        def send_message(self, msg):
            sent_messages.append(msg)

    monkeypatch.setattr(
        email_service,
        "get_smtp_config",
        lambda: {"host": "smtp.test.local", "port": 587, "username": "u", "password": "p", "from_email": "bot@nexadocs.org", "use_tls": True},
    )
    monkeypatch.setattr(email_service.smtplib, "SMTP", _FakeSMTP)
    ok3, code3, msg3 = email_service.send_support_email(
        ticket_ref="NX-3",
        sender_email="user@test.org\r\nBcc: evil@attacker.org",
        subject="Hello\r\nInjected",
        message="Real message body",
    )
    assert ok3 and code3 == "sent" and "help@nexadocs.org" in msg3
    assert len(sent_messages) == 1
    assert sent_messages[0]["To"] == "help@nexadocs.org"
    assert "\r" not in sent_messages[0]["Subject"] and "\n" not in sent_messages[0]["Subject"]
    assert "Bcc" not in sent_messages[0]

    # 4. SMTP failure -> failed (never fakes sent!)
    def _boom(*_a, **_kw):
        raise RuntimeError("SMTP auth failed")

    monkeypatch.setattr(email_service.smtplib, "SMTP", _boom)
    ok4, code4, msg4 = email_service.send_support_email(
        ticket_ref="NX-4", sender_email="u@test.org", subject="Help", message="Body text here."
    )
    assert not ok4 and code4 == "failed" and "could not deliver" in msg4.lower()


def test_app_base_url_blocks_localhost_in_production(monkeypatch: pytest.MonkeyPatch) -> None:
    def _cfg(env: str, url: str):
        def _reader(k: str, d: str = "") -> str:
            if k == "APP_ENV":
                return env
            if k == "APP_BASE_URL":
                return url
            return d
        return _reader

    # Production ignores localhost and falls back to deployed URL
    monkeypatch.setattr(email_service, "read_config_value", _cfg("production", "http://localhost:8501"))
    assert email_service.get_app_base_url() == "https://rag-nexadocs.streamlit.app"

    monkeypatch.setattr(email_service, "read_config_value", _cfg("production", ""))
    assert email_service.get_app_base_url() == "https://rag-nexadocs.streamlit.app"

    monkeypatch.setattr(email_service, "read_config_value", _cfg("production", "https://rag-nexadocs.streamlit.app/"))
    assert email_service.get_app_base_url() == "https://rag-nexadocs.streamlit.app"

    # Development keeps localhost
    monkeypatch.setattr(email_service, "read_config_value", _cfg("development", "http://localhost:8501"))
    assert email_service.get_app_base_url() == "http://localhost:8501"


def test_supabase_signup_sets_redirect_and_verifies_email_token_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    import src.auth.supabase_auth_service as sas

    monkeypatch.setattr(sas, "get_app_base_url", lambda: "https://rag-nexadocs.streamlit.app")
    captured: dict[str, object] = {}

    class _FakeAuth:
        def sign_up(self, payload):
            captured["signup"] = payload
            return SimpleNamespace(
                user=SimpleNamespace(id="11111111-1111-4111-8111-111111111111", identities=[{"id": "1"}]),
                session=None,
            )

        def verify_otp(self, payload):
            captured["otp"] = payload
            return SimpleNamespace(user=SimpleNamespace(id="11111111-1111-4111-8111-111111111111"))

    svc = SupabaseAuthService(client_factory=lambda _tok: SimpleNamespace(auth=_FakeAuth()))
    ok, _, _ = svc.register_user("Alice Test", "alice@test.org", "StrongPass1", "StrongPass1")
    assert ok
    assert captured["signup"]["options"]["email_redirect_to"] == "https://rag-nexadocs.streamlit.app"

    v_ok, v_msg = svc.verify_email_confirmation_token_hash("tok-hash-123", otp_type="signup")
    assert v_ok and "confirmed" in v_msg.lower()
    assert captured["otp"] == {"token_hash": "tok-hash-123", "type": "signup"}


def test_ui_footer_and_contact_cleaned_and_no_global_private_cache() -> None:
    pages_info_src = (ROOT / "src/ui/pages_info.py").read_text(encoding="utf-8")
    assert "Configurable Support Email" not in pages_info_src
    assert "Anti-Spam Protection" not in pages_info_src
    assert "[support@example.com]" not in pages_info_src
    assert "Your support message will be sent to:" in pages_info_src
    assert "send_support_email(" in pages_info_src

    # Features & How It Works preserved in footer
    assert '("Features", "#features")' in pages_info_src
    assert '("How It Works", "#how-it-works")' in pages_info_src

    # No private user data in global @st.cache_data / @st.cache_resource
    app_src = (ROOT / "app.py").read_text(encoding="utf-8")
    assert "tour-sticky-marker" in app_src
    assert "position: sticky !important;" in app_src
    assert "auth_verified_at" in app_src
    assert "@st.cache_data(show_spinner=False)\ndef build_luxury_css" in app_src
