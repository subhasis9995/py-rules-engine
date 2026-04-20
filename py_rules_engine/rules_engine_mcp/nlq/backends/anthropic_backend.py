"""
Anthropic (Claude) LLM backend.

JSON mode is achieved by prefilling the assistant turn with ``{`` and
setting ``stop_sequences=["}\n\n"]`` — Anthropic's recommended approach for
structured JSON output on models that don't yet support a native JSON mode.
"""

from __future__ import annotations

import logging

from rules_engine_mcp.exceptions import LLMBackendError
from rules_engine_mcp.logging_utils import get_logger
from rules_engine_mcp.nlq.backends import AbstractLLMBackend

logger = get_logger(__name__)
_stdlib_logger = logging.getLogger(__name__)


class AnthropicBackend(AbstractLLMBackend):
    """
    Async Anthropic (Claude) backend.

    Args:
        api_key: Plain-text API key.
        model:   Claude model name, e.g. ``"claude-3-5-sonnet-20241022"``.
        timeout: Per-request HTTP timeout in seconds.
    """

    def __init__(self, api_key: str, model: str, timeout: float) -> None:
        try:
            from anthropic import AsyncAnthropic  # type: ignore[import-untyped]
        except ImportError as exc:
            raise ImportError(
                "anthropic is required for the Anthropic backend. "
                "Install it with: pip install 'py-rules-engine-mcp[anthropic]'"
            ) from exc

        self._client = AsyncAnthropic(api_key=api_key, timeout=timeout)
        self._model = model

    @property
    def backend_name(self) -> str:
        return "anthropic"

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
            "Calling Anthropic API",
            extra={"backend": "anthropic", "model": self._model, "json_mode": json_mode},
        )

        messages: list[dict] = [{"role": "user", "content": user_prompt}]

        kwargs: dict = {
            "model": self._model,
            "system": system_prompt,
            "messages": messages,
            "max_tokens": 4096,
        }

        # Prefill assistant turn to force JSON output.
        if json_mode:
            kwargs["messages"].append({"role": "assistant", "content": "["})

        try:
            response = await self._client.messages.create(**kwargs)
        except Exception as exc:
            _stdlib_logger.debug("Anthropic API error (raw): %s", exc)
            logger.error("Anthropic API returned an error. Check DEBUG logs for details.")
            raise LLMBackendError(
                "Anthropic API returned an unexpected error. Verify the API key and model name."
            ) from exc

        raw = response.content[0].text if response.content else ""

        # Restore the prefilled bracket.
        text = ("[" + raw).strip() if json_mode else raw.strip()

        logger.debug("Anthropic response received", extra={"response_length": len(text)})
        return text

    async def health_check(self) -> bool:
        """Minimal test call to verify API reachability."""
        try:
            await self._client.messages.create(
                model=self._model,
                messages=[{"role": "user", "content": "ping"}],
                max_tokens=1,
            )
            return True
        except Exception:
            return False
