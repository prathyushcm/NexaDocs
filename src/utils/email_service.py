"""Email delivery & application base URL configuration helpers for NexaDocs.

Design guarantees:
- Reads configuration from Streamlit secrets first, then environment variables.
- Never hardcodes or displays placeholder addresses like `support@example.com`.
- Single source of truth (`get_support_email()`) ensures the recipient displayed
  in the Contact & Support UI is identical to the actual SMTP destination.
- Never pretends an email was sent when SMTP is unconfigured or fails.
- Protects against CRLF header injection and never logs passwords or tokens.
- Uses Python standard library `smtplib` only (zero paid services or dependencies).
"""

from __future__ import annotations

import logging
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

logger = logging.getLogger("nexadocs.email")

PRODUCTION_APP_URL: str = "https://rag-nexadocs.streamlit.app"
DELIVERY_FAILED_MESSAGE: str = (
    "Your support ticket was saved, but email delivery failed. Please try again later."
)
_EMAIL_RE = re.compile(r"^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$")
_LOCAL_HOSTS = ("localhost", "127.0.0.1", "0.0.0.0", "[::1]", "::1")
_PLACEHOLDER_EMAILS = frozenset(
    {
        "support@example.com",
        "admin@example.com",
        "you@example.com",
        "noreply@example.com",
        "user@example.com",
    }
)


def read_config_value(name: str, default: str = "") -> str:
    """Read a non-empty config value from Streamlit secrets first, then env vars."""
    try:
        import streamlit as st

        if name in st.secrets:
            raw_val = st.secrets[name]
            if raw_val is not None:
                val = str(raw_val).strip()
                if val:
                    return val
    except Exception:
        pass
    val = os.getenv(name, "").strip()
    return val if val else default


def _sanitize_header(value: str, max_len: int = 200) -> str:
    """Strip CR/LF control characters to prevent SMTP header injection."""
    return re.sub(r"[\r\n\x00]+", " ", str(value or "")).strip()[:max_len]


def _is_localhost_url(url: str) -> bool:
    low = (url or "").strip().lower()
    return any(f"://{h}" in low or low.startswith(f"{h}:") for h in _LOCAL_HOSTS)


def get_app_base_url() -> str | None:
    """Return the verified redirect base URL for email confirmation & password reset.

    - In production (`APP_ENV=production`), `localhost` is NEVER returned; defaults
      safely to `https://rag-nexadocs.streamlit.app`.
    - In local development, honors `APP_BASE_URL` (including `http://localhost:8501`),
      or returns `None` to let Supabase Dashboard's Site URL handle redirects.
    """
    app_env = read_config_value("APP_ENV", "development").lower()
    raw_url = read_config_value("APP_BASE_URL", "").rstrip("/")

    if app_env == "production":
        if not raw_url or _is_localhost_url(raw_url):
            if raw_url and _is_localhost_url(raw_url):
                logger.warning("Ignoring localhost APP_BASE_URL in production mode; using deployed URL.")
            return PRODUCTION_APP_URL
        return raw_url

    if raw_url and raw_url.startswith(("https://", "http://")):
        return raw_url
    return None


def get_support_email() -> str:
    """Return the configured real support receiving email, or `''` if unset/placeholder."""
    raw = read_config_value("SUPPORT_EMAIL", "").strip()
    if not raw:
        return ""
    if raw.startswith("[") and raw.endswith("]"):
        return ""
    if raw.lower() in _PLACEHOLDER_EMAILS:
        return ""
    if not _EMAIL_RE.match(raw):
        return ""
    return raw


def get_smtp_config() -> dict[str, object] | None:
    """Return SMTP settings when host, username, and password are all configured."""
    host = read_config_value("SMTP_HOST", "")
    username = read_config_value("SMTP_USERNAME", "")
    password = read_config_value("SMTP_PASSWORD", "")

    required = {
        "SMTP_HOST": host,
        "SMTP_USERNAME": username,
        "SMTP_PASSWORD": password,
    }
    missing = [name for name, val in required.items() if not val]
    if missing:
        if len(missing) < len(required):
            logger.warning("SMTP is partially configured; missing: %s", ", ".join(missing))
        return None

    raw_port = read_config_value("SMTP_PORT", "587")
    try:
        port = int(raw_port)
        if not (1 <= port <= 65535):
            raise ValueError("port out of range")
    except ValueError:
        logger.warning("Invalid SMTP_PORT value; falling back to 587.")
        port = 587

    raw_from = _sanitize_header(read_config_value("SMTP_FROM_EMAIL", ""), 254)
    if raw_from and _EMAIL_RE.match(raw_from):
        from_email = raw_from
    else:
        if raw_from:
            logger.warning("Invalid SMTP_FROM_EMAIL format; falling back to SMTP_USERNAME.")
        from_email = _sanitize_header(username, 254)

    use_tls = read_config_value("SMTP_USE_TLS", "true").lower() not in (
        "0",
        "false",
        "no",
        "off",
    )
    return {
        "host": host,
        "port": port,
        "username": username,
        "password": password,
        "from_email": from_email,
        "use_tls": use_tls,
    }


def check_smtp_status() -> dict[str, object]:
    """Return non-sensitive diagnostic status for support email delivery (no network calls)."""
    missing = [
        name
        for name in ("SMTP_HOST", "SMTP_USERNAME", "SMTP_PASSWORD")
        if not read_config_value(name, "")
    ]
    cfg = get_smtp_config()
    if cfg is None:
        mode = "unconfigured"
    elif int(cfg["port"]) == 465:
        mode = "ssl"
    elif bool(cfg["use_tls"]):
        mode = "starttls"
    else:
        mode = "plain"
    return {
        "support_email_configured": bool(get_support_email()),
        "smtp_configured": cfg is not None,
        "missing_vars": missing,
        "mode": mode,
    }


def is_smtp_configured() -> bool:
    """Return True when SMTP delivery credentials are configured."""
    return get_smtp_config() is not None


def send_support_email(
    *,
    ticket_ref: str,
    sender_email: str,
    subject: str,
    message: str,
) -> tuple[bool, str, str]:
    """Send a support ticket notification to the exact address returned by `get_support_email()`.

    Returns `(delivered, status_code, user_message)`:
    - `"sent"`: confirmed accepted by SMTP server with no refused recipients
    - `"not_configured"`: `SUPPORT_EMAIL` is not configured
    - `"smtp_not_configured"`: `SUPPORT_EMAIL` is set, SMTP credentials are missing
    - `"failed"`: SMTP delivery raised an error or refused recipient
    """
    recipient = get_support_email()
    if not recipient:
        return (
            False,
            "not_configured",
            "No support receiving email address is configured yet, so no email was sent.",
        )

    smtp_cfg = get_smtp_config()
    if smtp_cfg is None:
        return (
            False,
            "smtp_not_configured",
            f"Direct email delivery is not configured yet. You can email {recipient} directly and include your reference.",
        )

    safe_ref = _sanitize_header(ticket_ref, 40)
    safe_sender = _sanitize_header(sender_email, 254)
    safe_subject = _sanitize_header(subject, 160)
    sender_display = safe_sender if safe_sender else "Not provided"
    body = (
        f"New NexaDocs Support Request\n"
        f"Reference: {safe_ref}\n"
        f"From: {sender_display}\n"
        f"Subject: {safe_subject}\n"
        f"\n"
        f"{str(message or '').strip()}\n"
    )

    msg = EmailMessage()
    msg["From"] = _sanitize_header(str(smtp_cfg["from_email"]), 254)
    msg["To"] = recipient
    msg["Subject"] = f"[NexaDocs {safe_ref}] {safe_subject}"
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid()
    if _EMAIL_RE.match(safe_sender):
        msg["Reply-To"] = safe_sender
    msg.set_content(body)

    host = str(smtp_cfg["host"])
    port = int(smtp_cfg["port"])
    username = str(smtp_cfg["username"])
    password = str(smtp_cfg["password"])
    use_tls = bool(smtp_cfg["use_tls"])
    ssl_context = ssl.create_default_context()

    try:
        # Port 465 always uses implicit SSL/TLS regardless of SMTP_USE_TLS.
        if port == 465:
            with smtplib.SMTP_SSL(host, port, timeout=15, context=ssl_context) as server:
                server.ehlo()
                server.login(username, password)
                refused = server.send_message(msg)
        else:
            with smtplib.SMTP(host, port, timeout=15) as server:
                server.ehlo()
                if use_tls:
                    server.starttls(context=ssl_context)
                    server.ehlo()
                server.login(username, password)
                refused = server.send_message(msg)

        if refused:
            logger.warning(
                "Support email delivery refused by SMTP server (refused_count=%d).",
                len(refused),
            )
            return False, "failed", DELIVERY_FAILED_MESSAGE

        return True, "sent", f"Your support message has been sent to {recipient}."
    except smtplib.SMTPAuthenticationError as exc:
        logger.warning(
            "Support email delivery failed: SMTPAuthenticationError (code=%s).",
            exc.smtp_code,
        )
        return False, "failed", DELIVERY_FAILED_MESSAGE
    except smtplib.SMTPRecipientsRefused as exc:
        logger.warning(
            "Support email delivery failed: SMTPRecipientsRefused (refused_count=%d).",
            len(exc.recipients),
        )
        return False, "failed", DELIVERY_FAILED_MESSAGE
    except smtplib.SMTPSenderRefused as exc:
        logger.warning(
            "Support email delivery failed: SMTPSenderRefused (code=%s).",
            exc.smtp_code,
        )
        return False, "failed", DELIVERY_FAILED_MESSAGE
    except smtplib.SMTPConnectError as exc:
        logger.warning(
            "Support email delivery failed: SMTPConnectError (code=%s).",
            exc.smtp_code,
        )
        return False, "failed", DELIVERY_FAILED_MESSAGE
    except smtplib.SMTPServerDisconnected:
        logger.warning("Support email delivery failed: SMTPServerDisconnected.")
        return False, "failed", DELIVERY_FAILED_MESSAGE
    except smtplib.SMTPException as exc:
        logger.warning("Support email delivery failed: %s.", type(exc).__name__)
        return False, "failed", DELIVERY_FAILED_MESSAGE
    except (TimeoutError, OSError) as exc:
        logger.warning(
            "Support email delivery failed: %s (errno=%s).",
            type(exc).__name__,
            getattr(exc, "errno", None),
        )
        return False, "failed", DELIVERY_FAILED_MESSAGE
    except Exception as exc:
        logger.warning("Support email delivery failed: %s.", type(exc).__name__)
        return False, "failed", DELIVERY_FAILED_MESSAGE
