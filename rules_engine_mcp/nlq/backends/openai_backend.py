"""
OpenAI LLM backend (compatible with Azure OpenAI via base_url override).

Uses the official ``openai`` async client.  JSON mode is requested via
``response_format={"type": "json_object"}`` which is supported by GPT-4o
and later models.

For Azure OpenAI, set:
  - ``RULES_ENGINE__NLQ__LLM_BACKEND=openai``
  - ``RULES_ENGINE__NLQ__LLM_MODEL=gpt-4o``
  - ``RULES_ENGINE__NLQ__LLM_API_KEY=<azure-api-key>``
  - ``OPENAI_BASE_URL=https://<resource>.openai.azure.com/``
  - ``OPENAI_API_VERSION=2024-02-01``
"""

from __future__ import annotations

import logging

from rules_engine_mcp.exceptions import LLMBackendError
from rules_engine_mcp.logging_utils import get_logger
from rules_engine_mcp.nlq.backends import AbstractLLMBackend

logger = get_logger(__name__)
_stdlib_logger = logging.getLogger(__name__)


class OpenAIBackend(AbstractLLMBackend):
    """
    Async OpenAI (or Azure OpenAI) backend using the ``openai`` SDK.

    Args:
        api_key: Plain-text API key.
        model:   Model identifier, e.g. ``"gpt-4o"``.
        timeout: Per-request HTTP timeout in seconds.
    """

    def __init__(self, api_key: str, model: str, timeout: float) -> None:
        try:
            from openai import AsyncOpenAI  # type: ignore[import-untyped]
        except ImportError as exc:
            raise ImportError(
                "openai is required for the OpenAI backend. "
                "Install it with: pip install 'py-rules-engine-mcp[openai]'"
            ) from exc

        self._client = AsyncOpenAI(api_key=api_key, timeout=timeout)
        self._model = model

    @property
    def backend_name(self) -> str:
        return "openai"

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
        logger.info(
            "Calling OpenAI API",
            extra={"backend": "openai", "model": self._model, "json_mode": json_mode},
        )

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

        kwargs: dict = {"model": self._model, "messages": messages}
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}

        try:
            response = await self._client.chat.completions.create(**kwargs)
        except Exception as exc:
            _stdlib_logger.debug("OpenAI API error (raw): %s", exc)
            logger.error("OpenAI API returned an error. Check DEBUG logs for details.")
            raise LLMBackendError(
                "OpenAI API returned an unexpected error. Verify the API key and model name."
            ) from exc

        text = (response.choices[0].message.content or "").strip()
        logger.debug("OpenAI response received", extra={"response_length": len(text)})
        return text

    async def health_check(self) -> bool:
        """Send a minimal request to verify API connectivity."""
        try:
            await self._client.chat.completions.create(
                model=self._model,
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=1,
            )
            return True
        except Exception:
            return False
