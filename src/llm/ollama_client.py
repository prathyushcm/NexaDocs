"""HTTP client wrapper for a locally running Ollama server."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
import json
from typing import Any

import requests

from config.settings import settings
from src.llm.prompt_templates import SYSTEM_PROMPT
from src.utils.logger import get_logger

logger = get_logger(__name__)


class OllamaError(Exception):
    """Raised when Ollama is unreachable, missing the requested model, or fails."""


@dataclass
class OllamaStatus:
    """Health status snapshot for the local Ollama service."""

    running: bool
    model_available: bool
    base_url: str
    selected_model: str
    available_models: list[str]
    message: str


class OllamaClient:
    """Lightweight REST client for Ollama (no paid APIs or cloud dependencies)."""

    def __init__(
        self,
        base_url: str = settings.ollama_base_url,
        model: str = settings.ollama_model,
        timeout: int = settings.ollama_timeout_seconds,
        temperature: float = settings.llm_temperature,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.temperature = temperature
        self._session = requests.Session()

    def _model_matches(self, candidate: str, target: str) -> bool:
        """Match exact model name or tag-implied default (e.g., 'llama3.2' vs 'llama3.2:latest')."""
        cand = candidate.strip().lower()
        tgt = target.strip().lower()
        if cand == tgt:
            return True
        if ":" not in tgt and cand == f"{tgt}:latest":
            return True
        if ":" not in cand and tgt == f"{cand}:latest":
            return True
        return False

    def list_models(self) -> list[str]:
        """Return model names currently pulled in local Ollama."""
        try:
            response = self._session.get(f"{self.base_url}/api/tags", timeout=5)
            response.raise_for_status()
            payload = response.json()
            models = payload.get("models", [])
            return [str(m.get("name", "")) for m in models if m.get("name")]
        except requests.RequestException as exc:
            raise OllamaError(
                f"Cannot connect to Ollama at {self.base_url}. "
                "Please ensure Ollama is installed and running (`ollama serve`)."
            ) from exc

    def check_status(self) -> OllamaStatus:
        """Inspect whether Ollama is reachable and whether the selected model is pulled."""
        try:
            available = self.list_models()
        except OllamaError as exc:
            return OllamaStatus(
                running=False,
                model_available=False,
                base_url=self.base_url,
                selected_model=self.model,
                available_models=[],
                message=str(exc),
            )

        has_model = any(self._model_matches(m, self.model) for m in available)
        if has_model:
            msg = f"Ollama is running and model '{self.model}' is ready."
        else:
            msg = (
                f"Ollama is running, but model '{self.model}' is not installed locally. "
                f"Run: `ollama pull {self.model}`"
            )
        return OllamaStatus(
            running=True,
            model_available=has_model,
            base_url=self.base_url,
            selected_model=self.model,
            available_models=available,
            message=msg,
        )

    def generate(
        self,
        prompt: str,
        system_prompt: str = SYSTEM_PROMPT,
        temperature: float | None = None,
    ) -> str:
        """Generate a completion using Ollama's local /api/chat endpoint."""
        temp = self.temperature if temperature is None else temperature
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
            "stream": False,
            "options": {
                "temperature": temp,
            },
        }

        try:
            response = self._session.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=self.timeout,
            )
        except requests.ConnectionError as exc:
            raise OllamaError(
                f"Could not connect to Ollama at {self.base_url}. "
                "Start Ollama with `ollama serve` and try again."
            ) from exc
        except requests.Timeout as exc:
            raise OllamaError(
                f"Ollama timed out after {self.timeout}s while generating with '{self.model}'."
            ) from exc
        except requests.RequestException as exc:
            raise OllamaError(f"Ollama request failed: {exc}") from exc

        if response.status_code == 404:
            raise OllamaError(
                f"Model '{self.model}' was not found in Ollama. "
                f"Download it first with: `ollama pull {self.model}`"
            )

        if response.status_code >= 400:
            detail = ""
            try:
                detail = response.json().get("error", response.text)
            except Exception:
                detail = response.text
            raise OllamaError(
                f"Ollama returned HTTP {response.status_code}: {detail}"
            )

        try:
            data = response.json()
            content = data.get("message", {}).get("content", "")
            if not content:
                content = data.get("response", "")
            return str(content).strip()
        except ValueError as exc:
            raise OllamaError(f"Invalid JSON response from Ollama: {exc}") from exc

    def generate_stream(
        self,
        prompt: str,
        system_prompt: str = SYSTEM_PROMPT,
        temperature: float | None = None,
    ) -> Iterator[str]:
        """Stream completion tokens progressively from Ollama's /api/chat endpoint."""
        temp = self.temperature if temperature is None else temperature
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": prompt},
            ],
            "stream": True,
            "options": {
                "temperature": temp,
            },
        }

        try:
            response = self._session.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=self.timeout,
                stream=True,
            )
        except requests.ConnectionError as exc:
            raise OllamaError(
                f"Could not connect to Ollama at {self.base_url}. "
                "Start Ollama with `ollama serve` and try again."
            ) from exc
        except requests.Timeout as exc:
            raise OllamaError(
                f"Ollama timed out after {self.timeout}s while generating with '{self.model}'."
            ) from exc
        except requests.RequestException as exc:
            raise OllamaError(f"Ollama request failed: {exc}") from exc

        try:
            if response.status_code == 404:
                raise OllamaError(
                    f"Model '{self.model}' was not found in Ollama. "
                    f"Download it first with: `ollama pull {self.model}`"
                )
            if response.status_code >= 400:
                detail = ""
                try:
                    detail = response.json().get("error", response.text)
                except Exception:
                    detail = response.text
                raise OllamaError(
                    f"Ollama returned HTTP {response.status_code}: {detail}"
                )

            for raw_line in response.iter_lines(decode_unicode=True):
                if not raw_line:
                    continue
                try:
                    chunk = json.loads(raw_line)
                except ValueError:
                    continue
                if chunk.get("error"):
                    raise OllamaError(f"Ollama error: {chunk['error']}")
                token = chunk.get("message", {}).get("content", "")
                if not token:
                    token = chunk.get("response", "")
                if token:
                    yield str(token)
                if chunk.get("done"):
                    break
        finally:
            response.close()
