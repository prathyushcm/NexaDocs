"""Download and SHA-256-verify official all-MiniLM-L6-v2 ONNX FP32 assets.

Uses only the Python standard library so production ONNX images do not require
PyTorch, transformers, or huggingface-hub.
"""

from __future__ import annotations

import hashlib
import os
import sys
import urllib.request
from pathlib import Path

DEFAULT_HF_REPO_ID = "sentence-transformers/all-MiniLM-L6-v2"
DEFAULT_HF_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
DEFAULT_ONNX_REL_PATH = "onnx/model.onnx"
DEFAULT_TOKENIZER_REL_PATH = "tokenizer.json"
DEFAULT_ONNX_SHA256 = "6fd5d72fe4589f189f8ebc006442dbb529bb7ce38f8082112682524616046452"
DEFAULT_TOKENIZER_SHA256 = "be50c3628f2bf5bb5e3a7f17b1f74611b2561a3a27eeab05e5aa30f411572037"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest().lower()


def _download_verified(url: str, dest: Path, expected_sha256: str) -> Path:
    if not url.startswith("https://"):
        raise ValueError(f"Refusing non-HTTPS model download URL: {url}")

    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        if not expected_sha256 or sha256_file(dest) == expected_sha256.lower():
            return dest
        dest.unlink()

    tmp_path = dest.with_suffix(dest.suffix + ".tmp")
    if tmp_path.exists():
        tmp_path.unlink()

    digest = hashlib.sha256()
    req = urllib.request.Request(url, headers={"User-Agent": "NexaDocs-EmbeddingService/1.1"})
    try:
        with urllib.request.urlopen(req, timeout=180) as resp, tmp_path.open("wb") as fh:
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                fh.write(chunk)
                digest.update(chunk)
        actual = digest.hexdigest().lower()
        if expected_sha256 and actual != expected_sha256.lower():
            raise RuntimeError(
                f"SHA-256 mismatch for {dest.name}: expected {expected_sha256.lower()}, got {actual}."
            )
        tmp_path.replace(dest)
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise
    return dest


def resolve_default_cache_dir() -> Path:
    explicit = os.getenv("EMBEDDING_MODEL_CACHE_DIR", "").strip()
    if explicit:
        return Path(explicit)
    # Vercel Functions have a read-only app filesystem and 500 MB writable /tmp.
    if os.getenv("VERCEL", "").strip():
        return Path("/tmp/nexadocs_onnx")
    return Path.home() / ".cache" / "nexadocs_onnx"


def ensure_onnx_assets(
    cache_dir: str | Path | None = None,
    repo_id: str | None = None,
    revision: str | None = None,
    expected_onnx_sha256: str | None = None,
    expected_tokenizer_sha256: str | None = None,
) -> tuple[Path, Path]:
    resolved_dir = Path(cache_dir) if cache_dir else resolve_default_cache_dir()
    resolved_repo = (repo_id or os.getenv("EMBEDDING_HF_REPO_ID", DEFAULT_HF_REPO_ID)).strip()
    resolved_rev = (revision or os.getenv("EMBEDDING_HF_REVISION", DEFAULT_HF_REVISION)).strip()

    is_default_model = (
        resolved_repo == DEFAULT_HF_REPO_ID and resolved_rev == DEFAULT_HF_REVISION
    )
    onnx_sha = (
        expected_onnx_sha256
        if expected_onnx_sha256 is not None
        else os.getenv(
            "EMBEDDING_EXPECTED_ONNX_SHA256",
            DEFAULT_ONNX_SHA256 if is_default_model else "",
        ).strip()
    )
    tok_sha = (
        expected_tokenizer_sha256
        if expected_tokenizer_sha256 is not None
        else os.getenv(
            "EMBEDDING_EXPECTED_TOKENIZER_SHA256",
            DEFAULT_TOKENIZER_SHA256 if is_default_model else "",
        ).strip()
    )

    base_url = f"https://huggingface.co/{resolved_repo}/resolve/{resolved_rev}"
    model_path = _download_verified(
        f"{base_url}/{DEFAULT_ONNX_REL_PATH}",
        resolved_dir / "model.onnx",
        onnx_sha,
    )
    tok_path = _download_verified(
        f"{base_url}/{DEFAULT_TOKENIZER_REL_PATH}",
        resolved_dir / "tokenizer.json",
        tok_sha,
    )
    return model_path, tok_path


def main() -> int:
    model_path, tok_path = ensure_onnx_assets()
    print(
        f"Verified ONNX assets ready: model={model_path.name} "
        f"({model_path.stat().st_size / (1024 * 1024):.2f} MB), "
        f"tokenizer={tok_path.name} ({tok_path.stat().st_size / 1024:.1f} KB)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
