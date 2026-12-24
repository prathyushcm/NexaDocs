"""Targeted tests for support email delivery, redirect URL safety, and UX/tour hygiene."""

from __future__ import annotations

import logging
import smtplib
from pathlib import Path
from types import SimpleNamespace

import pytest

from src.auth.supabase_auth_service import SupabaseAuthService
from src.utils import email_service

ROOT = Path(__file__).resolve().parent.parent
EXPECTED_FAILURE_MSG = "Your support ticket was saved, but email delivery failed. Please try again later."


def test_support_email_rejects_placeholders_and_accepts_real(monkeypatch: pytest.MonkeyPatch) -> None:
    for placeholder in ("", "[support@example.com]", "support@example.com", "not-an-email"):
        monkeypatch.setattr(email_service, "read_config_value", lambda k, d="", _v=placeholder: _v if k == "SUPPORT_EMAIL" else d)
        assert email_service.get_support_email() == ""

    monkeypatch.setattr(email_service, "read_config_value", lambda k, d="": "real-owner@mydomain.org" if k == "SUPPORT_EMAIL" else d)
    assert email_service.get_support_email() == "real-owner@mydomain.org"


def test_read_config_value_preserves_toml_false_boolean(monkeypatch: pytest.MonkeyPatch) -> None:
    import streamlit as st

    monkeypatch.setattr(st, "secrets", {"SMTP_USE_TLS": False, "SMTP_PORT": 465})
    assert email_service.read_config_value("SMTP_USE_TLS", "true") == "False"
    assert email_service.read_config_value("SMTP_PORT", "587") == "465"


def test_get_smtp_config_partial_logs_missing_names_only(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    values = {"SMTP_HOST": "smtp.test.local", "SMTP_USERNAME": "sender@test.local", "SMTP_PASSWORD": ""}
    monkeypatch.setattr(email_service, "read_config_value", lambda k, d="": values.get(k, d))

    with caplog.at_level(logging.WARNING, logger="nexadocs.email"):
        assert email_service.get_smtp_config() is None

    assert "SMTP_PASSWORD" in caplog.text
    assert "sender@test.local" not in caplog.text
    status = email_service.check_smtp_status()
    assert status["smtp_configured"] is False
    assert status["missing_vars"] == ["SMTP_PASSWORD"]
    assert status["mode"] == "unconfigured"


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

    # 3. SMTP configured (port 587 STARTTLS) -> sends strictly to get_support_email() & strips CRLF header injection
    sent_messages = []
    events: list[str] = []

    class _FakeSMTP:
        def __init__(self, host, port, timeout=None) -> None:
            events.append(f"init:{host}:{port}:{timeout}")

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def ehlo(self):
            events.append("ehlo")

        def starttls(self, context=None):
            events.append(f"starttls:{context is not None}")

        def login(self, user, pwd):
            events.append(f"login:{user}")

        def send_message(self, msg):
            sent_messages.append(msg)
            return {}

    monkeypatch.setattr(
        email_service,
        "get_smtp_config",
        lambda: {"host": "smtp.test.local", "port": 587, "username": "u", "password": "secret-password-xyz", "from_email": "bot@nexadocs.org", "use_tls": True},
    )
    monkeypatch.setattr(email_service.smtplib, "SMTP", _FakeSMTP)
    ok3, code3, msg3 = email_service.send_support_email(
        ticket_ref="NX-3",
        sender_email="user@test.org\r\nBcc: evil@attacker.org",
        subject="Hello\r\nInjected",
        message="Real message body\nLine two",
    )
    assert ok3 and code3 == "sent" and "help@nexadocs.org" in msg3
    assert events == ["init:smtp.test.local:587:15", "ehlo", "starttls:True", "ehlo", "login:u"]
    assert len(sent_messages) == 1
    sent_msg = sent_messages[0]
    assert sent_msg["To"] == "help@nexadocs.org"
    assert sent_msg["From"] == "bot@nexadocs.org"
    assert sent_msg["Date"] is not None
    assert sent_msg["Message-ID"] is not None
    assert "\r" not in sent_msg["Subject"] and "\n" not in sent_msg["Subject"]
    assert "NX-3" in sent_msg["Subject"]
    assert "Bcc" not in sent_msg
    body_text = sent_msg.get_content()
    assert "Reference: NX-3" in body_text
    assert "Real message body\nLine two" in body_text

    # 4. SMTP port 465 uses SMTP_SSL EVEN WHEN SMTP_USE_TLS is True
    ssl_events: list[str] = []

    class _FakeSMTPSSL:
        def __init__(self, host, port, timeout=None, context=None) -> None:
            ssl_events.append(f"ssl_init:{host}:{port}:{timeout}:{context is not None}")

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def ehlo(self):
            ssl_events.append("ehlo")

        def login(self, user, _pwd):
            ssl_events.append(f"login:{user}")

        def send_message(self, msg):
            sent_messages.append(msg)
            return {}

    monkeypatch.setattr(
        email_service,
        "get_smtp_config",
        lambda: {"host": "smtp.gmail.com", "port": 465, "username": "u@gmail.com", "password": "secret-password-xyz", "from_email": "u@gmail.com", "use_tls": True},
    )
    monkeypatch.setattr(email_service.smtplib, "SMTP_SSL", _FakeSMTPSSL)
    monkeypatch.setattr(email_service.smtplib, "SMTP", lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("Must use SMTP_SSL on port 465")))
    ok_ssl, code_ssl, msg_ssl = email_service.send_support_email(
        ticket_ref="NX-SSL", sender_email="caller@test.org", subject="SSL Test", message="Port 465 SSL body"
    )
    assert ok_ssl and code_ssl == "sent" and "help@nexadocs.org" in msg_ssl
    assert ssl_events == ["ssl_init:smtp.gmail.com:465:15:True", "ehlo", "login:u@gmail.com"]
    assert sent_messages[-1]["Reply-To"] == "caller@test.org"
    assert "From: caller@test.org" in sent_messages[-1].get_content()


def test_send_support_email_handles_refused_auth_and_network_errors(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    secret_pwd = "super-secret-smtp-password-999"
    monkeypatch.setattr(email_service, "get_support_email", lambda: "help@nexadocs.org")
    monkeypatch.setattr(
        email_service,
        "get_smtp_config",
        lambda: {"host": "smtp.test.local", "port": 587, "username": "u", "password": secret_pwd, "from_email": "bot@nexadocs.org", "use_tls": True},
    )

    # 1. Refused recipient returned by send_message() -> MUST NOT report sent!
    class _RefusingSMTP:
        def __init__(self, *_a, **_kw) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def ehlo(self):
            pass

        def starttls(self, context=None):
            pass

        def login(self, *_a):
            pass

        def send_message(self, _msg):
            return {"help@nexadocs.org": (550, b"Mailbox unavailable")}

    monkeypatch.setattr(email_service.smtplib, "SMTP", _RefusingSMTP)
    with caplog.at_level(logging.WARNING, logger="nexadocs.email"):
        ok_ref, code_ref, msg_ref = email_service.send_support_email(
            ticket_ref="NX-REF", sender_email="u@test.org", subject="Help", message="Body text here."
        )
    assert not ok_ref and code_ref == "failed" and msg_ref == EXPECTED_FAILURE_MSG
    assert "refused_count=1" in caplog.text
    assert secret_pwd not in caplog.text

    # 2. Incorrect credentials -> SMTPAuthenticationError logged safely without password
    class _AuthFailSMTP(_RefusingSMTP):
        def login(self, *_a):
            raise smtplib.SMTPAuthenticationError(535, f"Bad credentials {secret_pwd}".encode("utf-8"))

    caplog.clear()
    monkeypatch.setattr(email_service.smtplib, "SMTP", _AuthFailSMTP)
    with caplog.at_level(logging.WARNING, logger="nexadocs.email"):
        ok_auth, code_auth, msg_auth = email_service.send_support_email(
            ticket_ref="NX-AUTH", sender_email="u@test.org", subject="Help", message="Body text here."
        )
    assert not ok_auth and code_auth == "failed" and msg_auth == EXPECTED_FAILURE_MSG
    assert "SMTPAuthenticationError" in caplog.text
    assert "535" in caplog.text
    assert secret_pwd not in caplog.text
    assert secret_pwd not in msg_auth

    # 3. Network timeout / connection error -> failed with exact message
    def _timeout(*_a, **_kw):
        raise TimeoutError("SMTP timed out")

    caplog.clear()
    monkeypatch.setattr(email_service.smtplib, "SMTP", _timeout)
    with caplog.at_level(logging.WARNING, logger="nexadocs.email"):
        ok_net, code_net, msg_net = email_service.send_support_email(
            ticket_ref="NX-NET", sender_email="u@test.org", subject="Help", message="Body text here."
        )
    assert not ok_net and code_net == "failed" and msg_net == EXPECTED_FAILURE_MSG
    assert "TimeoutError" in caplog.text

    # 4. Generic SMTPException -> failed with exact message
    class _SMTPExc(_RefusingSMTP):
        def send_message(self, _msg):
            raise smtplib.SMTPException("relay denied")

    caplog.clear()
    monkeypatch.setattr(email_service.smtplib, "SMTP", _SMTPExc)
    with caplog.at_level(logging.WARNING, logger="nexadocs.email"):
        ok_exc, code_exc, msg_exc = email_service.send_support_email(
            ticket_ref="NX-EXC", sender_email="u@test.org", subject="Help", message="Body text here."
        )
    assert not ok_exc and code_exc == "failed" and msg_exc == EXPECTED_FAILURE_MSG
    assert "SMTPException" in caplog.text


def test_send_support_email_missing_sender_sets_not_provided(monkeypatch: pytest.MonkeyPatch) -> None:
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

        def starttls(self, context=None):
            pass

        def login(self, *_a):
            pass

        def send_message(self, msg):
            sent_messages.append(msg)
            return {}

    monkeypatch.setattr(email_service, "get_support_email", lambda: "help@nexadocs.org")
    monkeypatch.setattr(
        email_service,
        "get_smtp_config",
        lambda: {"host": "smtp.test.local", "port": 587, "username": "u", "password": "p", "from_email": "bot@nexadocs.org", "use_tls": True},
    )
    monkeypatch.setattr(email_service.smtplib, "SMTP", _FakeSMTP)
    ok, code, _ = email_service.send_support_email(
        ticket_ref="NX-NOSENDER", sender_email="", subject="No sender", message="Complete message text."
    )
    assert ok and code == "sent"
    assert "Reply-To" not in sent_messages[0]
    assert "From: Not provided" in sent_messages[0].get_content()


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
    assert "get_support_email" not in pages_info_src
    assert "Your support message will be sent to:" not in pages_info_src
    assert "sup_email =" not in pages_info_src
    assert "sup_part" not in pages_info_src
    assert "SUPPORT_EMAIL" not in pages_info_src
    assert "Support email delivery is currently unavailable. Your request can still be submitted and saved." in pages_info_src
    assert "Your support request has been submitted successfully. Thank you for contacting NexaDocs." in pages_info_src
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


def test_support_email_never_rendered_in_pages_info_but_still_delivered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import contextlib
    from src.ui import pages_info

    secret_recipient = "private-support-inbox@example.org"
    rendered: list[str] = []

    class _DummyCtx:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    class _FakeSt:
        def __init__(self) -> None:
            self.session_state: dict[str, object] = {}
            self._submit = False

        def markdown(self, body, **_kw):
            rendered.append(str(body))

        def warning(self, body, **_kw):
            rendered.append(f"WARNING:{body}")

        def success(self, body, **_kw):
            rendered.append(f"SUCCESS:{body}")

        def error(self, body, **_kw):
            rendered.append(f"ERROR:{body}")

        def info(self, body, **_kw):
            rendered.append(f"INFO:{body}")

        def caption(self, body, **_kw):
            rendered.append(f"CAPTION:{body}")

        def container(self, **_kw):
            return _DummyCtx()

        def form(self, *_a, **_kw):
            return _DummyCtx()

        def empty(self):
            e = SimpleNamespace(container=lambda: _DummyCtx(), empty=lambda: None)
            return e

        def expander(self, label, **_kw):
            rendered.append(str(label))
            return _DummyCtx()

        def columns(self, spec, **_kw):
            n = spec if isinstance(spec, int) else len(spec)
            return [_DummyCtx() for _ in range(n)]

        def button(self, label, **_kw):
            rendered.append(str(label))
            return False

        def text_input(self, _label, value="", **_kw):
            return value

        def text_area(self, _label, value="", **_kw):
            return value

        def form_submit_button(self, _label, **_kw):
            return self._submit

        def rerun(self):
            raise _RerunSignal()

    class _RerunSignal(Exception):
        pass

    fake_st = _FakeSt()
    monkeypatch.setattr(pages_info, "st", fake_st)

    # Configure real recipient & SMTP internally via email_service
    monkeypatch.setattr(email_service, "get_support_email", lambda: secret_recipient)
    monkeypatch.setattr(
        email_service,
        "get_smtp_config",
        lambda: {
            "host": "smtp.test.local",
            "port": 587,
            "username": "bot@example.org",
            "password": "p",
            "from_email": "bot@example.org",
            "use_tls": True,
        },
    )
    delivered_msgs = []

    class _FakeSMTP:
        def __init__(self, *_a, **_kw) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def ehlo(self):
            pass

        def starttls(self, context=None):
            pass

        def login(self, *_a):
            pass

        def send_message(self, msg):
            delivered_msgs.append(msg)
            return {}

    monkeypatch.setattr(email_service.smtplib, "SMTP", _FakeSMTP)

    fake_auth = SimpleNamespace(
        get_policy_acceptances=lambda _uid: [],
        create_support_ticket=lambda *_a, **_kw: (True, "Saved", "NX-20261224-ABC123"),
    )
    noop = lambda *_a, **_kw: None

    # 1. Render Privacy Policy, Terms, Data Deletion, Contact & Support, and both footers
    pages_info.render_privacy_policy(fake_auth, None, noop)
    pages_info.render_terms_of_service(noop)
    pages_info.render_data_deletion_page(False, noop, noop, noop)
    pages_info.render_contact_support(fake_auth, None, noop, noop, False, noop, noop)
    pages_info.render_footer(authenticated=False, start_tour=noop, sign_out=noop)
    pages_info.render_footer(authenticated=True, start_tour=noop, sign_out=noop)

    combined = "\n".join(rendered)
    assert secret_recipient not in combined
    assert "Your support message will be sent to:" not in combined
    assert "Contact & Support page" in combined

    # 2. Submit when delivery succeeds -> email still goes to secret_recipient, UI hides it & shows ticket ref
    rendered.clear()
    fake_st._submit = True
    with contextlib.suppress(_RerunSignal):
        pages_info.render_contact_support(fake_auth, None, noop, noop, False, noop, noop)
    assert len(delivered_msgs) == 1
    assert delivered_msgs[0]["To"] == secret_recipient
    flash_level, flash_text = fake_st.session_state["sup_submit_flash"]
    assert flash_level == "success"
    assert "Your support request has been submitted successfully. Thank you for contacting NexaDocs." in flash_text
    assert "NX-20261224-ABC123" in flash_text
    assert secret_recipient not in flash_text

    # 3. Submit when unconfigured -> neutral message (no email/config details) & keeps ticket ref
    rendered.clear()
    monkeypatch.setattr(email_service, "get_smtp_config", lambda: None)
    with contextlib.suppress(_RerunSignal):
        pages_info.render_contact_support(fake_auth, None, noop, noop, False, noop, noop)
    flash_level_u, flash_text_u = fake_st.session_state["sup_submit_flash"]
    assert flash_level_u == "warning"
    assert "Support email delivery is currently unavailable." in flash_text_u
    assert "NX-20261224-ABC123" in flash_text_u
    assert secret_recipient not in flash_text_u
    assert "SUPPORT_EMAIL" not in flash_text_u

    # 4. Page load warning when unavailable is neutral
    rendered.clear()
    fake_st._submit = False
    pages_info.render_contact_support(fake_auth, None, noop, noop, False, noop, noop)
    assert any(
        "WARNING:Support email delivery is currently unavailable. Your request can still be submitted and saved." == item
        for item in rendered
    )
    assert secret_recipient not in "\n".join(rendered)
    assert "SUPPORT_EMAIL" not in "\n".join(rendered)

    # 5. Submit when SMTP fails -> accurate failure message & keeps ticket ref, hides email
    def _boom(*_a, **_kw):
        raise smtplib.SMTPException("relay denied")

    monkeypatch.setattr(
        email_service,
        "get_smtp_config",
        lambda: {"host": "smtp.test.local", "port": 587, "username": "u", "password": "p", "from_email": "bot@example.org", "use_tls": True},
    )
    monkeypatch.setattr(email_service.smtplib, "SMTP", _boom)
    fake_st._submit = True
    with contextlib.suppress(_RerunSignal):
        pages_info.render_contact_support(fake_auth, None, noop, noop, False, noop, noop)
    flash_level_f, flash_text_f = fake_st.session_state["sup_submit_flash"]
    assert flash_level_f == "error"
    assert EXPECTED_FAILURE_MSG in flash_text_f
    assert "NX-20261224-ABC123" in flash_text_f
    assert secret_recipient not in flash_text_f
