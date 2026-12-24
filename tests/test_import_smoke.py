"""Clean-process import smoke tests for email_service and SupabaseAuthService.

Verifies that neither module depends on `src.utils.logger` during initialization,
eliminating the Streamlit Cloud startup `KeyError: 'src.utils.logger'` import chain.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _run_fresh_import(code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=30,
    )


@pytest.mark.parametrize(
    "snippet",
    [
        # 1. email_service standalone must not pull in src.utils.logger
        (
            "import sys; "
            "from src.utils.email_service import get_app_base_url, get_support_email, send_support_email; "
            "assert 'src.utils.logger' not in sys.modules; "
            "print('OK')"
        ),
        # 2. supabase_auth_service standalone must not pull in src.utils.logger
        (
            "import sys; "
            "from src.auth.supabase_auth_service import SupabaseAuthService; "
            "assert 'src.utils.logger' not in sys.modules; "
            "assert SupabaseAuthService is not None; "
            "print('OK')"
        ),
        # 3. email_service -> supabase_auth_service order
        (
            "from src.utils.email_service import get_app_base_url; "
            "from src.auth.supabase_auth_service import SupabaseAuthService; "
            "assert callable(get_app_base_url) and SupabaseAuthService is not None; "
            "print('OK')"
        ),
        # 4. supabase_auth_service -> email_service order
        (
            "from src.auth.supabase_auth_service import SupabaseAuthService; "
            "from src.utils.email_service import get_app_base_url; "
            "assert callable(get_app_base_url) and SupabaseAuthService is not None; "
            "print('OK')"
        ),
        # 5. logger -> email_service -> supabase_auth_service order
        (
            "from src.utils.logger import get_logger; "
            "from src.utils.email_service import get_app_base_url; "
            "from src.auth.supabase_auth_service import SupabaseAuthService; "
            "assert callable(get_logger) and callable(get_app_base_url) and SupabaseAuthService is not None; "
            "print('OK')"
        ),
        # 6. pages_info -> supabase_auth_service order
        (
            "from src.ui.pages_info import render_footer, render_contact_support; "
            "from src.auth.supabase_auth_service import SupabaseAuthService; "
            "assert callable(render_footer) and callable(render_contact_support) and SupabaseAuthService is not None; "
            "print('OK')"
        ),
        # 7. Concurrent multi-threaded first import (mimics multi-session Streamlit Cloud startup)
        (
            "import threading\nerrs = []\n"
            "def w1():\n"
            "  try:\n"
            "    from src.auth.supabase_auth_service import SupabaseAuthService\n"
            "  except Exception as e:\n"
            "    errs.append(repr(e))\n"
            "def w2():\n"
            "  try:\n"
            "    from src.utils.email_service import get_app_base_url, send_support_email\n"
            "  except Exception as e:\n"
            "    errs.append(repr(e))\n"
            "def w3():\n"
            "  try:\n"
            "    from src.utils.logger import get_logger\n"
            "  except Exception as e:\n"
            "    errs.append(repr(e))\n"
            "threads = [threading.Thread(target=f) for f in (w1, w2, w3, w1, w2)]\n"
            "[t.start() for t in threads]\n[t.join() for t in threads]\n"
            "assert not errs, errs\nprint('OK')"
        ),
    ],
)
def test_clean_process_import_order(snippet: str) -> None:
    res = _run_fresh_import(snippet)
    assert res.returncode == 0, f"STDOUT={res.stdout}\nSTDERR={res.stderr}"
    assert "OK" in res.stdout
