"""Playwright E2E, security-header, responsive layout, and visual check for NexaDocs web/.

Does NOT create real accounts, mutate Supabase data, or send real emails.
Runs against a local `next start` instance (default http://127.0.0.1:3125).
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE_URL = os.getenv("NEXADOCS_TEST_URL", "http://127.0.0.1:3125").rstrip("/")
SCREENSHOT_DIR = os.getenv("NEXADOCS_SCREENSHOT_DIR", "").strip()

PUBLIC_ROUTES = [
    "/",
    "/login",
    "/signup",
    "/forgot-password",
    "/reset-password",
    "/about",
    "/help",
    "/faq",
    "/privacy",
    "/terms",
    "/data-deletion",
    "/contact",
]

PROTECTED_ROUTES = [
    "/dashboard",
    "/documents",
    "/chat",
    "/knowledge-base",
    "/evaluation",
    "/settings",
]

STALE_PHRASES = [
    "UI Preview",
    "Phases 4 and 5",
    "Create Account UI",
    "Open Dashboard Preview",
]

EXPECTED_SECURITY_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "strict-origin-when-cross-origin",
}


def _check_no_overflow(page, label: str) -> None:
    metrics = page.evaluate(
        "() => ({ scrollW: document.documentElement.scrollWidth, clientW: document.documentElement.clientWidth })"
    )
    assert metrics["scrollW"] <= metrics["clientW"] + 1, (
        f"Horizontal overflow on {label}: scrollWidth={metrics['scrollW']} > clientWidth={metrics['clientW']}"
    )


def _check_a11y_basics(page, route: str) -> None:
    info = page.evaluate(
        """() => {
          const lang = document.documentElement.getAttribute('lang');
          const h1Count = document.querySelectorAll('h1').length;
          const badButtons = Array.from(document.querySelectorAll('button')).filter(b => {
            const text = (b.innerText || '').trim();
            const label = (b.getAttribute('aria-label') || '').trim();
            return !text && !label;
          }).length;
          return { lang, h1Count, badButtons };
        }"""
    )
    assert info["lang"] == "en", f"Missing/wrong <html lang> on {route}: {info['lang']}"
    assert info["h1Count"] == 1, f"Expected 1 <h1> on {route}, got {info['h1Count']}"
    assert info["badButtons"] == 0, f"Found {info['badButtons']} unlabeled button(s) on {route}"


def _shot(page, name: str) -> None:
    if not SCREENSHOT_DIR:
        return
    out = Path(SCREENSHOT_DIR)
    out.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(out / name), full_page=True)


def main() -> int:
    results: dict[str, object] = {
        "public_routes_ok": [],
        "protected_redirects_ok": [],
        "security_headers_ok": False,
        "api_checks": {},
        "console_errors": [],
        "page_errors": [],
        "interactions": {},
        "responsive_checked": [],
    }

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()

        console_errors: list[str] = []
        page_errors: list[str] = []
        page.on(
            "console",
            lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
        )
        page.on("pageerror", lambda err: page_errors.append(str(err)))

        # 1. Public & info routes at desktop 1440x900
        for route in PUBLIC_ROUTES:
            resp = page.goto(f"{BASE_URL}{route}", wait_until="networkidle")
            assert resp is not None and resp.status == 200, f"{route} returned {resp.status if resp else None}"

            if route == "/":
                headers = {k.lower(): v for k, v in resp.headers.items()}
                for hk, hv in EXPECTED_SECURITY_HEADERS.items():
                    assert headers.get(hk) == hv, f"Header {hk} mismatch: {headers.get(hk)}"
                assert "permissions-policy" in headers, "Missing Permissions-Policy header"
                results["security_headers_ok"] = True

            body_text = page.locator("body").inner_text()
            assert len(body_text.strip()) > 30, f"Empty content on {route}"
            for stale in STALE_PHRASES:
                assert stale not in body_text, f"Stale Phase 3 text '{stale}' found on {route}"
            if route in {"/contact", "/privacy", "/terms", "/data-deletion", "/help", "/faq"}:
                assert "support@example.com" not in body_text.lower(), (
                    f"Placeholder support@example.com leaked on {route}"
                )
                assert not re.search(
                    r"\byour support message will be sent to\b", body_text, re.I
                ), f"Support recipient disclosure leaked on {route}"

            _check_no_overflow(page, f"desktop:{route}")
            _check_a11y_basics(page, route)
            results["public_routes_ok"].append(route)

            if route == "/":
                _shot(page, "landing_dark_desktop.png")
            elif route == "/login":
                _shot(page, "login_dark_desktop.png")
            elif route == "/signup":
                _shot(page, "signup_dark_desktop.png")
            elif route == "/contact":
                _shot(page, "contact_dark_desktop.png")

        # 2. Theme toggle persistence (dark -> light -> reload)
        page.goto(f"{BASE_URL}/", wait_until="networkidle")
        assert page.evaluate("() => document.documentElement.getAttribute('data-theme')") == "dark"
        page.get_by_role("button", name="Switch to light theme").click()
        assert page.evaluate("() => document.documentElement.getAttribute('data-theme')") == "light"
        _shot(page, "landing_light_desktop.png")
        page.reload(wait_until="networkidle")
        assert page.evaluate("() => document.documentElement.getAttribute('data-theme')") == "light"
        page.get_by_role("button", name="Switch to dark theme").click()
        results["interactions"]["theme_toggle_persists"] = True

        # 3. Auth form validation & password visibility toggles (no real submission)
        page.goto(f"{BASE_URL}/login", wait_until="networkidle")
        page.fill("#login-email", "not-an-email")
        page.get_by_role("button", name="Sign In").click()
        assert page.locator("form [role='alert']").inner_text().lower().find("valid email") >= 0
        assert page.locator("#login-password").get_attribute("type") == "password"
        page.get_by_role("button", name="Show password").click()
        assert page.locator("#login-password").get_attribute("type") == "text"
        results["interactions"]["login_validation_and_toggle"] = True

        page.goto(f"{BASE_URL}/signup", wait_until="networkidle")
        page.fill("#signup-name", "A")
        page.get_by_role("button", name="Create Account").click()
        assert "2 and 100" in page.locator("form [role='alert']").inner_text()
        page.fill("#signup-name", "Test User")
        page.fill("#signup-email", "test@example.org")
        page.fill("#signup-password", "weak")
        page.fill("#signup-confirm", "weak")
        page.get_by_role("button", name="Create Account").click()
        assert "at least 8" in page.locator("form [role='alert']").inner_text().lower()
        page.fill("#signup-password", "StrongPass1")
        page.fill("#signup-confirm", "Different1")
        page.get_by_role("button", name="Create Account").click()
        assert "do not match" in page.locator("form [role='alert']").inner_text().lower()
        page.fill("#signup-confirm", "StrongPass1")
        page.get_by_role("button", name="Create Account").click()
        assert "privacy policy" in page.locator("form [role='alert']").inner_text().lower()
        results["interactions"]["signup_validation"] = True

        page.goto(f"{BASE_URL}/forgot-password", wait_until="networkidle")
        page.fill("#forgot-email", "bad")
        page.get_by_role("button", name="Send Reset Link").click()
        assert "valid email" in page.locator("form [role='alert']").inner_text().lower()
        results["interactions"]["forgot_password_validation"] = True

        page.goto(f"{BASE_URL}/reset-password", wait_until="networkidle")
        assert "no active password recovery session" in page.locator("body").inner_text().lower()
        results["interactions"]["reset_password_no_session_state"] = True

        # 4. Protected routes fail closed when unauthenticated / unconfigured
        for route in PROTECTED_ROUTES:
            page.goto(f"{BASE_URL}{route}", wait_until="networkidle")
            assert "/login" in page.url, f"Protected route {route} did not redirect to /login: {page.url}"
            results["protected_redirects_ok"].append(route)

        # 5. API readiness & fail-closed checks
        health_resp = context.request.get(f"{BASE_URL}/api/health")
        assert health_resp.status == 200
        health = health_resp.json()
        assert health.get("status") == "ok"
        assert set(health.keys()) == {
            "status",
            "supabaseConfigured",
            "geminiConfigured",
            "embeddingServiceConfigured",
            "supportEmailAvailable",
        }
        results["api_checks"]["health"] = health

        sup_resp = context.request.get(f"{BASE_URL}/api/support")
        assert sup_resp.status == 200
        assert set(sup_resp.json().keys()) == {"available"}
        results["api_checks"]["support_get"] = sup_resp.json()

        samples_resp = context.request.get(f"{BASE_URL}/api/documents/samples")
        assert samples_resp.status == 200
        assert "available" in samples_resp.json()
        results["api_checks"]["samples_get"] = samples_resp.json()

        for api_route in ["/api/documents", "/api/profile", "/api/chat/conversations", "/api/evaluate"]:
            r = context.request.get(f"{BASE_URL}{api_route}")
            assert r.status in {401, 503}, f"{api_route} returned {r.status}"
            results["api_checks"][api_route] = r.status

        # Cross-origin mutation blocked with 403
        csrf_resp = context.request.post(
            f"{BASE_URL}/api/support",
            headers={"Origin": "https://attacker.example", "Content-Type": "application/json"},
            data=json.dumps({"email": "a@b.co", "subject": "hi", "message": "hello world test"}),
        )
        assert csrf_resp.status == 403, f"Expected 403 for cross-origin POST, got {csrf_resp.status}"
        results["api_checks"]["csrf_cross_origin_status"] = csrf_resp.status

        # 6. Tablet (768x1024) & Mobile (390x844) overflow checks + screenshots
        for label, vp in [("tablet", {"width": 768, "height": 1024}), ("mobile", {"width": 390, "height": 844})]:
            page.set_viewport_size(vp)
            for route in ["/", "/login", "/signup", "/help", "/contact"]:
                page.goto(f"{BASE_URL}{route}", wait_until="networkidle")
                _check_no_overflow(page, f"{label}:{route}")
                results["responsive_checked"].append(f"{label}:{route}")
                if route == "/" and label == "mobile":
                    _shot(page, "landing_dark_mobile.png")
                elif route == "/" and label == "tablet":
                    _shot(page, "landing_dark_tablet.png")

        results["console_errors"] = console_errors
        results["page_errors"] = page_errors
        browser.close()

    print(json.dumps(results, indent=2))
    if console_errors or page_errors:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
