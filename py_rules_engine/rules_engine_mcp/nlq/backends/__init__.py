"""
Abstract LLM backend interface.

All concrete backends (Gemini, OpenAI, Anthropic) implement this protocol.
The Strategy Pattern keeps the NLQRuleGenerator decoupled from any specific
LLM provider — swap backends by changing one environment variable.

Security (OWASP A2):
- API keys are never accepted as constructor arguments; they must be pre-loaded
  by each concrete implementation from the application settings / SecretStr.
- ``generate()`` never logs the ``user_prompt`` in full to avoid leaking PII.
"""

from __future__ import annotations

from abc import ABC, abstractmethod


class AbstractLLMBackend(ABC):
    """
    Contract for all LLM provider backends.

    Implementors must be thread-safe and async-native.  Each ``generate()``
    call is independent (no session state is maintained between calls).
    """

    # ------------------------------------------------------------------
    # Identity
    # ------------------------------------------------------------------

    @property
    @abstractmethod
    def backend_name(self) -> str:
        """Human-readable backend identifier used in logs (e.g. 'gemini')."""

    @property
    @abstractmethod
    def model_name(self) -> str:
        """The resolved model identifier sent to the API."""

    # ------------------------------------------------------------------
    # Core interface
    # ------------------------------------------------------------------

    @abstractmethod
    async def generate(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        session_id: str,
        json_mode: bool = True,
    ) -> str:
        """
        Call the LLM and return the raw text response.

        Args:
            system_prompt: Instructions that define the LLM's role and output
                           format.  Should be stable across retries.
            user_prompt:   The user-facing request assembled for this call
                           (schema context + NLQ + optional prior errors).
            session_id:    Correlation ID for structured log lines.
            json_mode:     When True, request the backend's native JSON output
                           mode to reduce markdown-fence wrapping.

        Returns:
            Raw string response from the LLM (expected to be valid JSON when
            ``json_mode=True``).

        Raises:
            LLMBackendError: On any API-level failure (timeout, rate-limit,
                             auth error).  Original error details are logged
                             at DEBUG level but NOT propagated to callers.
        """

    # ------------------------------------------------------------------
    # Health / readiness
    # ------------------------------------------------------------------

    async def health_check(self) -> bool:
        """
        Perform a lightweight connectivity check against the LLM API.

        Concrete backends may override this to send a minimal test prompt.
        Default implementation returns ``True`` (optimistic).
        """
        return True
