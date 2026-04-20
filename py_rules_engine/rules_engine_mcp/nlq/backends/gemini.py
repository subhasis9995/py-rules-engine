"""
Google Gemini LLM backend.

Uses the ``google-genai`` SDK (unified Google AI Python SDK ≥ 0.8).
JSON mode is enabled via ``response_mime_type="application/json"`` in the
generation config, which instructs Gemini to return a JSON-only response
without markdown fences.

OWASP A2: The API key is retrieved from ``NLQSettings.llm_api_key``
(a ``SecretStr``); ``get_secret_value()`` is called only at the point of
construction and the plain-text value is never stored as an instance attribute.
"""

from __future__ import annotations

import asyncio
import logging

from rules_engine_mcp.exceptions import LLMBackendError
from rules_engine_mcp.logging_utils import get_logger
from rules_engine_mcp.nlq.backends import AbstractLLMBackend

logger = get_logger(__name__)
_stdlib_logger = logging.getLogger(__name__)  # for SDK-level DEBUG only


class GeminiBackend(AbstractLLMBackend):
    """
    Async Gemini backend using ``google-genai``.

    Args:
        api_key:   Plain-text API key (extracted from SecretStr by the factory).
        model:     Gemini model name, e.g. ``"gemini-2.0-flash"``.
        timeout:   Per-request HTTP timeout in seconds.
    """

    def __init__(self, api_key: str, model: str, timeout: float) -> None:
        # Import lazily so the package is importable even without google-genai installed.
        try:
            from google import genai  # type: ignore[import-untyped]
            from google.genai import types as genai_types  # type: ignore[import-untyped]
        except ImportError as exc:
            raise ImportError(
                "google-genai is required for the Gemini backend. "
                "Install it with: pip install 'py-rules-engine-mcp[gemini]'"
            ) from exc

        self._client = genai.Client(api_key=api_key)
        self._genai_types = genai_types
        self._model = model
        self._timeout = timeout

    @property
    def backend_name(self) -> str:
        return "gemini"

    @property
    def model_name(self) -> str:
        return self._model

    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        session_id: str,
        json_mode: bool = True,
    ) -> str:
        """
        Call Gemini and return the raw text response.

        JSON mode is enabled by setting ``response_mime_type`` to
        ``"application/json"`` in the generation config.
        """
        logger.info(
            "Calling Gemini API",
            extra={"backend": "gemini", "model": self._model, "json_mode": json_mode},
        )

        config_kwargs: dict = {
            "system_instruction": system_prompt,
        }
        if json_mode:
            config_kwargs["response_mime_type"] = "application/json"

        try:
            response = await asyncio.wait_for(
                self._client.aio.models.generate_content(
                    model=self._model,
                    contents=user_prompt,
                    config=self._genai_types.GenerateContentConfig(**config_kwargs),
                ),
                timeout=self._timeout,
            )
        except TimeoutError as exc:
            logger.error("Gemini API timed out after %ss", self._timeout)
            raise LLMBackendError(f"Gemini API request timed out after {self._timeout}s.") from exc
        except Exception as exc:
            # Log the raw exception at DEBUG only (may contain quota details).
            _stdlib_logger.debug("Gemini API error (raw): %s", exc)
            logger.error("Gemini API returned an error. Check DEBUG logs for details.")
            raise LLMBackendError(
                "Gemini API returned an unexpected error. Verify the API key and model name."
            ) from exc

        text = response.text or ""
        logger.debug(
            "Gemini response received",
            extra={"response_length": len(text)},
        )
        return text

    async def health_check(self) -> bool:
        """Attempt a minimal 1-token generation to verify API reachability."""
        try:
            await self._client.aio.models.generate_content(
                model=self._model,
                contents="ping",
                config=self._genai_types.GenerateContentConfig(max_output_tokens=1),
            )
            return True
        except Exception:
            return False
