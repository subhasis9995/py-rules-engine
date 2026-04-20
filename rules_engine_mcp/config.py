"""
MCP server + NLQ configuration.

All values are loaded from environment variables (12-Factor) or the
project ``.env`` file.  LLM secrets are kept out of source control by design.

Env-var prefix: ``RULES_ENGINE__NLQ__``

Example .env additions::

    RULES_ENGINE__NLQ__LLM_BACKEND=gemini
    RULES_ENGINE__NLQ__LLM_MODEL=gemini-2.0-flash
    RULES_ENGINE__NLQ__LLM_API_KEY=AIza...
    RULES_ENGINE__NLQ__MAX_RETRIES=3
    RULES_ENGINE__NLQ__DEFAULT_FORMAT=json
    RULES_ENGINE__MCP__TRANSPORT=stdio
"""

from __future__ import annotations

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_SUPPORTED_BACKENDS = {"gemini", "openai", "anthropic"}
_SUPPORTED_FORMATS = {"json", "yaml"}
_SUPPORTED_TRANSPORTS = {"stdio", "sse"}


class NLQSettings(BaseSettings):
    """
    Configuration for the NLQ translation layer.

    All LLM credentials come from environment variables to conform with
    OWASP A2 (Broken Authentication) — secrets must never be hard-coded.
    """

    model_config = SettingsConfigDict(
        env_prefix="RULES_ENGINE__NLQ__",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- LLM Backend -------------------------------------------------------
    llm_backend: str = Field(
        default="gemini",
        description="LLM provider to use: 'gemini', 'openai', or 'anthropic'.",
    )
    llm_model: str = Field(
        default="gemini-2.0-flash",
        description="Model identifier passed to the backend SDK.",
    )
    llm_api_key: SecretStr = Field(
        ...,
        description="API key for the chosen LLM backend. NEVER log this value.",
    )

    # --- Generation --------------------------------------------------------
    max_retries: int = Field(
        default=3,
        ge=1,
        le=10,
        description="Maximum self-healing retry attempts on validation failure.",
    )
    default_format: str = Field(
        default="json",
        description="Default output format for saved rules: 'json' or 'yaml'.",
    )
    max_nlq_length: int = Field(
        default=2048,
        ge=64,
        le=8192,
        description="Maximum accepted length (chars) for an NLQ input. OWASP A1.",
    )
    llm_timeout_seconds: float = Field(
        default=60.0,
        ge=5.0,
        le=300.0,
        description="Per-call HTTP timeout for LLM API requests.",
    )

    @field_validator("llm_backend")
    @classmethod
    def validate_backend(cls, value: str) -> str:
        lower = value.lower()
        if lower not in _SUPPORTED_BACKENDS:
            raise ValueError(f"llm_backend must be one of {_SUPPORTED_BACKENDS}, got '{value}'.")
        return lower

    @field_validator("default_format")
    @classmethod
    def validate_format(cls, value: str) -> str:
        lower = value.lower()
        if lower not in _SUPPORTED_FORMATS:
            raise ValueError(f"default_format must be one of {_SUPPORTED_FORMATS}, got '{value}'.")
        return lower


class MCPSettings(BaseSettings):
    """Configuration for the MCP server runtime."""

    model_config = SettingsConfigDict(
        env_prefix="RULES_ENGINE__MCP__",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    transport: str = Field(
        default="stdio",
        description="MCP transport: 'stdio' for embedded agents, 'sse' for networked deployments.",
    )
    server_name: str = Field(
        default="PyRulesEngine",
        description="Human-readable server name surfaced to MCP clients.",
    )

    @field_validator("transport")
    @classmethod
    def validate_transport(cls, value: str) -> str:
        lower = value.lower()
        if lower not in _SUPPORTED_TRANSPORTS:
            raise ValueError(f"transport must be one of {_SUPPORTED_TRANSPORTS}, got '{value}'.")
        return lower


# ---------------------------------------------------------------------------
# Lazy singletons — built on first access, NOT at import time.
# This ensures the module is importable in tests without a .env file.
# ---------------------------------------------------------------------------

_nlq_settings: NLQSettings | None = None
_mcp_settings: MCPSettings | None = None


def get_nlq_settings() -> NLQSettings:
    """Return the NLQ settings singleton, creating it on first call."""
    global _nlq_settings
    if _nlq_settings is None:
        _nlq_settings = NLQSettings()  # type: ignore[call-arg]
    return _nlq_settings


def get_mcp_settings() -> MCPSettings:
    """Return the MCP settings singleton, creating it on first call."""
    global _mcp_settings
    if _mcp_settings is None:
        _mcp_settings = MCPSettings()
    return _mcp_settings
