"""
Application settings via pydantic-settings.

Configuration is loaded from environment variables (12-Factor App).
All sensitive settings have secure defaults.

Env var prefix: RULES_ENGINE__
Example: RULES_ENGINE__RULES_DIR=/mnt/data/rules
"""

from __future__ import annotations

from pathlib import Path

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Runtime configuration for PyRulesEngine.

    All values can be overridden via environment variables.
    """

    model_config = SettingsConfigDict(
        env_prefix="RULES_ENGINE__",
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Storage
    rules_dir: Path = Field(
        default=Path("rules"),
        description="Path to the directory containing rule JSON/YAML files.",
    )
    rules_recursive: bool = Field(
        default=True,
        description="If True, scan the rules directory recursively.",
    )

    # API
    api_host: str = Field(default="0.0.0.0", description="Host to bind the API server to.")  # noqa: S104 # nosec B104
    api_port: int = Field(default=8000, ge=1, le=65535, description="Port to listen on.")
    api_reload: bool = Field(default=False, description="Enable uvicorn auto-reload (dev only).")
    api_workers: int = Field(default=1, ge=1, le=64, description="Number of uvicorn workers.")

    # Observability
    log_level: str = Field(default="INFO", description="Logging level.")
    log_json: bool = Field(default=False, description="Output logs in JSON format.")

    # Security
    max_expression_length: int = Field(
        default=4096, ge=64, le=65536, description="Max chars in a rule expression."
    )
    max_rules_per_workflow: int = Field(
        default=500, ge=1, le=10000, description="Max rules allowed in a single workflow."
    )
    max_nesting_depth: int = Field(
        default=10, ge=1, le=50, description="Max nesting depth for rule trees."
    )

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, value: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = value.upper()
        if upper not in allowed:
            raise ValueError(f"log_level must be one of {allowed}")
        return upper


# Singleton instance — avoids re-parsing env vars on every import.
settings = Settings()
