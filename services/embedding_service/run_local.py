"""Local convenience launcher for the NexaDocs 384-dim embedding service.

Reads `EMBEDDING_SERVICE_SECRET` from `../../web/.env.local` if it is not
already set in the process environment, without printing or logging the value.
"""

from __future__ import annotations

import os
import pathlib
import sys


def _load_config_from_web_env() -> None:
    env_file = pathlib.Path(__file__).resolve().parents[2] / "web" / ".env.local"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        key = k.strip()
        val = v.strip().strip('"').strip("'")
        if key == "EMBEDDING_SERVICE_SECRET" and not os.getenv(key, "").strip():
            if val and "your_" not in val.lower():
                os.environ[key] = val
        elif key == "EMBEDDING_SERVICE_URL" and not os.getenv("EMBEDDING_SERVICE_PORT", "").strip():
            if ":" in val.rsplit("/", 1)[-1]:
                port_part = val.rstrip("/").rsplit(":", 1)[-1]
                if port_part.isdigit():
                    os.environ["EMBEDDING_SERVICE_PORT"] = port_part


def main() -> int:
    _load_config_from_web_env()
    if not os.getenv("EMBEDDING_SERVICE_SECRET", "").strip():
        print(
            "ERROR: EMBEDDING_SERVICE_SECRET is missing or still a placeholder in web/.env.local.",
            file=sys.stderr,
        )
        return 1

    import uvicorn

    service_dir = str(pathlib.Path(__file__).resolve().parent)
    if service_dir not in sys.path:
        sys.path.insert(0, service_dir)
    host = os.getenv("EMBEDDING_SERVICE_HOST", "127.0.0.1")
    port = int(os.getenv("EMBEDDING_SERVICE_PORT", "8001"))
    uvicorn.run("main:app", host=host, port=port, app_dir=service_dir, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
