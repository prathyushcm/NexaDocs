"""Google Gemini Free-Tier LLM client using the official `google-genai` SDK.

Security & Free-Tier Guarantees:
- Reads `GEMINI_API_KEY` securely from Streamlit secrets or environment variables.
- Never hardcodes, stores in config dataclasses, or logs the API key (redacts if echoed).
- Explicitly sets `vertexai=False` so requests only target Google AI Studio Gemini API.
- Strictly restricts models to verified free-tier-eligible Flash / Flash-Lite models;
  never silently switches to a paid model or paid API.
- Verifies live model availability via `client.models.list()` in `check_status()`.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Callable

from config.settings import settings
from src.llm.prompt_templates import SYSTEM_PROMPT
from src.utils.logger import get_logger

logger = get_logger("nexadocs.gemini")

# Verified active Google AI Studio free-tier Flash / Flash-Lite model IDs.
# Deprecated/retired models (gemini-2.0-flash, gemini-2.5-flash, gemini-3.5-flash)
# and paid-only flagship models (Pro / Carbon / Neon / Ultra) are excluded intentionally.
DEFAULT_FREE_TIER_MODEL: str = "gemini-3.5-flash-lite"
FREE_TIER_FLASH_MODELS: frozenset[str] = frozenset(
    {
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
        "gemini-3.6-flash",
        "gemini-3.8-flash",
    }
)


class GeminiError(Exception):
    """Raised when Gemini configuration, auth, quota, network, or generation fails."""


@dataclass
class GeminiStatus:
    """Health & availability snapshot for Google Gemini Free Tier."""

    running: bool
    model_available: bool
    base_url: str
    selected_model: str
    available_models: list[str]
    message: str
    provider: str = "gemini"


def _normalize_model_id(model_name: str) -> str:
    raw = str(model_name or "").strip()
    if raw.startswith("models/"):
        raw = raw[len("models/") :]
    return raw.lower()


def _redact_secret(text: str, secret: str) -> str:
    cleaned = str(text or "")
    if secret and len(secret) >= 6:
        cleaned = cleaned.replace(secret, "[REDACTED]")
    return cleaned


def get_gemini_api_key() -> str:
    """Read `GEMINI_API_KEY` from Streamlit secrets first, then environment variables."""
    try:
        import streamlit as st

        if "GEMINI_API_KEY" in st.secrets:
            val = str(st.secrets["GEMINI_API_KEY"] or "").strip()
            if val:
                return val
    except Exception:
        pass
    return os.getenv("GEMINI_API_KEY", "").strip()


def is_gemini_configured() -> bool:
    """Return True when a non-empty `GEMINI_API_KEY` is configured."""
    return bool(get_gemini_api_key())


def resolve_llm_backend(requested: str | None = None) -> str:
    """Resolve active LLM backend: strictly `'gemini'` or `'ollama'`."""
    choice = str(requested if requested is not None else settings.llm_backend).strip().lower()
    if choice == "ollama":
        return "ollama"
    if choice == "gemini":
        return "gemini"
    # "auto": use Gemini Free Tier when key is configured, otherwise local Ollama fallback
    return "gemini" if is_gemini_configured() else "ollama"


def validate_free_tier_model(model_name: str) -> str:
    """Normalize and enforce that the requested model is an approved free-tier Flash model."""
    normalized = _normalize_model_id(model_name)
    if normalized not in FREE_TIER_FLASH_MODELS:
        allowed = ", ".join(sorted(FREE_TIER_FLASH_MODELS))
        raise GeminiError(
            f"Model '{model_name}' is not allowed in NexaDocs free-tier-only mode. "
            f"Choose a verified free-tier Flash model: {allowed}. "
            "NexaDocs will never silently switch to a paid model."
        )
    return normalized


def _classify_gemini_error(exc: Exception, api_key: str, model_name: str) -> str:
    """Translate Gemini SDK / HTTP errors into safe, actionable user messages."""
    raw = _redact_secret(str(exc or ""), api_key)
    low = raw.lower()
    status_code = getattr(exc, "code", None)

    if (
        status_code == 429
        or "resource_exhausted" in low
        or "rate limit" in low
        or "quota" in low
        or "429" in low
        or "too many requests" in low
    ):
        return (
            "Google Gemini free-tier rate limit or quota has been reached. "
            "Please wait briefly and retry, or switch `LLM_BACKEND=ollama` for local inference."
        )

    if (
        status_code in (401, 403)
        or "api_key_invalid" in low
        or "api key not valid" in low
        or "invalid api key" in low
        or "permission_denied" in low
        or "unauthorized" in low
    ):
        return (
            "Your `GEMINI_API_KEY` was rejected as invalid or unauthorized. "
            "Verify the key in Google AI Studio and update your environment or Streamlit secrets."
        )

    if status_code == 404 or "not_found" in low or "is not found" in low or "deprecated" in low:
        allowed = ", ".join(sorted(FREE_TIER_FLASH_MODELS))
        return (
            f"Gemini model '{model_name}' is unavailable or retired for this API key. "
            f"Set `GEMINI_MODEL` to an available free-tier Flash model ({allowed})."
        )

    if "timeout" in low or "timed out" in low or "deadline" in low:
        return "Google Gemini request timed out. Please retry your question."

    if any(k in low for k in ("connect", "network", "dns", "name or service", "nodename", "ssl", "unavailable", "503")):
        return (
            "Could not reach the Google Gemini API due to a network or temporary service issue. "
            "Please retry or switch `LLM_BACKEND=ollama`."
        )

    return f"Google Gemini request failed ({type(exc).__name__}). Please retry."


class GeminiClient:
    """Free-tier Google Gemini client mirroring the `OllamaClient` interface."""

    provider: str = "gemini"

    def __init__(
        self,
        model: str = settings.gemini_model,
        timeout: int = settings.gemini_timeout_seconds,
        temperature: float = settings.llm_temperature,
        max_output_tokens: int = settings.gemini_max_output_tokens,
        *,
        api_key_provider: Callable[[], str] = get_gemini_api_key,
        client_factory: Callable[[str, int], Any] | None = None,
    ) -> None:
        self.model = _normalize_model_id(model or DEFAULT_FREE_TIER_MODEL)
        self.timeout = max(5, int(timeout))
        self.temperature = float(temperature)
        self.max_output_tokens = max(64, int(max_output_tokens))
        self._api_key_provider = api_key_provider
        self._client_factory = client_factory
        self._validate_error: str | None = None
        try:
            self.model = validate_free_tier_model(self.model)
        except GeminiError as exc:
            # Store validation error so UI still renders cleanly and fails loudly on use
            self._validate_error = str(exc)

    def _require_valid_model(self) -> str:
        if self._validate_error:
            raise GeminiError(self._validate_error)
        return validate_free_tier_model(self.model)

    def _get_api_key(self) -> str:
        key = (self._api_key_provider() or "").strip()
        if not key:
            raise GeminiError(
                "`GEMINI_API_KEY` is not configured. Add it to your environment or "
                "`.streamlit/secrets.toml`, or set `LLM_BACKEND=ollama` for local inference."
            )
        return key

    def _build_client(self, api_key: str) -> Any:
        if self._client_factory is not None:
            return self._client_factory(api_key, self.timeout)
        try:
            from google import genai
            from google.genai import types
        except ImportError as exc:
            raise GeminiError(
                "`google-genai` is not installed. Install it with: pip install google-genai"
            ) from exc
        return genai.Client(
            api_key=api_key,
            vertexai=False,
            http_options=types.HttpOptions(timeout=int(self.timeout * 1000)),
        )

    def _build_config(self, system_prompt: str, temperature: float) -> Any:
        if self._client_factory is not None:
            return {
                "system_instruction": system_prompt,
                "temperature": temperature,
                "max_output_tokens": self.max_output_tokens,
            }
        from google.genai import types

        return types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=temperature,
            max_output_tokens=self.max_output_tokens,
        )

    def list_models(self) -> list[str]:
        """List Gemini models accessible to the configured API key (free-tier Flash subset first)."""
        api_key = self._get_api_key()
        try:
            client = self._build_client(api_key)
            names: list[str] = []
            for m in client.models.list():
                raw_name = getattr(m, "name", None) or (m.get("name") if isinstance(m, dict) else "")
                norm = _normalize_model_id(str(raw_name))
                if not norm:
                    continue
                # Verify generateContent capability when metadata is exposed
                actions = getattr(m, "supported_actions", None) or (
                    m.get("supported_actions") if isinstance(m, dict) else None
                )
                if actions and not any("generatecontent" in str(a).lower() for a in actions):
                    continue
                names.append(norm)
            return sorted(set(names))
        except GeminiError:
            raise
        except Exception as exc:
            logger.warning("Gemini list_models failed: %s", type(exc).__name__)
            raise GeminiError(_classify_gemini_error(exc, api_key, self.model)) from exc

    def check_status(self) -> GeminiStatus:
        """Verify API key connectivity and whether the selected free-tier Flash model is available."""
        if self._validate_error:
            return GeminiStatus(
                running=False,
                model_available=False,
                base_url="Google AI Studio (Free Tier)",
                selected_model=self.model,
                available_models=[],
                message=self._validate_error,
            )
        try:
            available = self.list_models()
        except GeminiError as exc:
            return GeminiStatus(
                running=False,
                model_available=False,
                base_url="Google AI Studio (Free Tier)",
                selected_model=self.model,
                available_models=[],
                message=str(exc),
            )

        free_available = [m for m in available if m in FREE_TIER_FLASH_MODELS]
        has_model = self.model in available
        if has_model:
            msg = f"Gemini Free Tier is reachable and '{self.model}' is available."
        elif free_available:
            msg = (
                f"Gemini API is reachable, but '{self.model}' is not available for this key. "
                f"Available free-tier Flash models: {', '.join(free_available)}"
            )
        else:
            msg = (
                f"Gemini API is reachable, but no approved free-tier Flash model was returned "
                f"for '{self.model}'."
            )
        return GeminiStatus(
            running=True,
            model_available=has_model,
            base_url="Google AI Studio (Free Tier)",
            selected_model=self.model,
            available_models=free_available or available,
            message=msg,
        )

    def generate(
        self,
        prompt: str,
        system_prompt: str = SYSTEM_PROMPT,
        temperature: float | None = None,
    ) -> str:
        """Generate a grounded completion using Google Gemini Free Tier."""
        model_id = self._require_valid_model()
        api_key = self._get_api_key()
        temp = self.temperature if temperature is None else float(temperature)
        try:
            client = self._build_client(api_key)
            cfg = self._build_config(system_prompt, temp)
            response = client.models.generate_content(
                model=model_id,
                contents=prompt,
                config=cfg,
            )
            text = str(getattr(response, "text", "") or "").strip()
            if not text:
                raise GeminiError("Google Gemini returned an empty response. Please rephrase and retry.")
            return text
        except GeminiError:
            raise
        except Exception as exc:
            logger.warning("Gemini generate failed: %s", type(exc).__name__)
            raise GeminiError(_classify_gemini_error(exc, api_key, model_id)) from exc

    def generate_stream(
        self,
        prompt: str,
        system_prompt: str = SYSTEM_PROMPT,
        temperature: float | None = None,
    ) -> Iterator[str]:
        """Stream response chunks progressively from Google Gemini Free Tier."""
        model_id = self._require_valid_model()
        api_key = self._get_api_key()
        temp = self.temperature if temperature is None else float(temperature)
        try:
            client = self._build_client(api_key)
            cfg = self._build_config(system_prompt, temp)
            stream = client.models.generate_content_stream(
                model=model_id,
                contents=prompt,
                config=cfg,
            )
            for chunk in stream:
                piece = getattr(chunk, "text", None)
                if piece:
                    yield str(piece)
        except GeminiError:
            raise
        except Exception as exc:
            logger.warning("Gemini stream failed: %s", type(exc).__name__)
            raise GeminiError(_classify_gemini_error(exc, api_key, model_id)) from exc
