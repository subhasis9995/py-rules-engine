"""
Backend factory — maps config strings to concrete backend instances.

The Factory Pattern keeps server.py and the generator free of any
``if backend == "gemini": ...`` branching.  Adding a new provider is a
one-line registry addition here.
"""

from __future__ import annotations

from rules_engine_mcp.config import NLQSettings
from rules_engine_mcp.exceptions import LLMBackendError
from rules_engine_mcp.nlq.backends import AbstractLLMBackend


def create_backend(settings: NLQSettings) -> AbstractLLMBackend:
    """
    Instantiate and return the configured LLM backend.

    Args:
        settings: Resolved :class:`~rules_engine_mcp.config.NLQSettings`.

    Returns:
        A concrete :class:`AbstractLLMBackend` instance.

    Raises:
        LLMBackendError: If the backend name is not registered.
        ImportError:     If the required backend SDK is not installed.
    """
    api_key = settings.llm_api_key.get_secret_value()
    model = settings.llm_model
    timeout = settings.llm_timeout_seconds

    _registry = {
        "gemini": _build_gemini,
        "openai": _build_openai,
        "anthropic": _build_anthropic,
    }

    builder = _registry.get(settings.llm_backend)
    if builder is None:
        raise LLMBackendError(
            f"Unknown LLM backend '{settings.llm_backend}'. "
            f"Supported backends: {sorted(_registry.keys())}."
        )

    return builder(api_key=api_key, model=model, timeout=timeout)


# ---------------------------------------------------------------------------
# Private builder helpers (one per backend)
# ---------------------------------------------------------------------------


def _build_gemini(api_key: str, model: str, timeout: float) -> AbstractLLMBackend:
    from rules_engine_mcp.nlq.backends.gemini import GeminiBackend

    return GeminiBackend(api_key=api_key, model=model, timeout=timeout)


def _build_openai(api_key: str, model: str, timeout: float) -> AbstractLLMBackend:
    from rules_engine_mcp.nlq.backends.openai_backend import OpenAIBackend

    return OpenAIBackend(api_key=api_key, model=model, timeout=timeout)


def _build_anthropic(api_key: str, model: str, timeout: float) -> AbstractLLMBackend:
    from rules_engine_mcp.nlq.backends.anthropic_backend import AnthropicBackend

    return AnthropicBackend(api_key=api_key, model=model, timeout=timeout)
