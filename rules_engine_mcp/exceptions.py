"""
Exception hierarchy for the NLQ layer.

All MCP-layer exceptions derive from ``MCPRulesEngineError`` so callers can
catch either the base class or a specific subclass as appropriate.

OWASP Notes:
- Messages never expose raw LLM API responses or internal stack traces.
- Error codes follow the ``MCP_xxx`` namespace to distinguish them from the
  core ``RE_xxx`` codes used by the rules_engine package.
"""

from __future__ import annotations


class MCPRulesEngineError(Exception):
    """Base exception for all MCP / NLQ layer errors."""

    code: str = "MCP_000"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(code={self.code}, message={self.message!r})"


class NLQInputError(MCPRulesEngineError):
    """
    Raised when the NLQ input fails pre-processing validation.

    Example: input exceeds the configured maximum length,
    contains null bytes, or is an empty string.
    """

    code = "MCP_101"


class LLMBackendError(MCPRulesEngineError):
    """
    Raised when the LLM backend returns an error or times out.

    The original API error detail is *not* included in the message to
    avoid leaking quota/rate-limit information to untrusted callers.
    """

    code = "MCP_201"


class NLQGenerationError(MCPRulesEngineError):
    """
    Raised when the NLQ generator exhausts all self-healing retries
    without producing a schema-valid workflow.
    """

    code = "MCP_301"

    def __init__(self, nlq_preview: str, attempts: int) -> None:
        super().__init__(
            f"Failed to generate a valid workflow after {attempts} attempt(s). "
            f"Review your NLQ description (preview: '{nlq_preview[:80]}')."
        )
        self.attempts = attempts


class StorageWriteError(MCPRulesEngineError):
    """Raised when the generated workflow cannot be saved to storage."""

    code = "MCP_401"


class WorkflowSchemaError(MCPRulesEngineError):
    """Raised when a user-supplied workflow dict fails Pydantic validation."""

    code = "MCP_501"
