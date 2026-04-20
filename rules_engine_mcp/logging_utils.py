"""
Session-aware structured logging utilities.

Design
------
Each MCP tool invocation generates a UUID session ID (``sid``).  The ID is
stored in an ``asyncio``-safe ``contextvars.ContextVar`` so that *every*
downstream coroutine — backends, validators, storage — can read it without
passing it explicitly through every function signature.

Usage
-----
::

    from rules_engine_mcp.logging_utils import get_logger, new_session, set_session_id

    # At the top of each MCP tool handler:
    sid = new_session()          # generates + sets a fresh UUID in the context

    log = get_logger(__name__)
    log.info("Tool invoked", tool="generate_rule_from_nlq", nlq_len=len(nlq))

    # Deep inside NLQRuleGenerator (no sid argument needed):
    log = get_logger(__name__)
    log.debug("Calling LLM", backend="gemini", attempt=1)

Log format
----------
``[2026-04-20 10:00:00] [INFO ] [sid=a3f1b2c9] [rules_engine_mcp.nlq.generator] Tool invoked ...``
"""

from __future__ import annotations

import contextvars
import logging
import uuid
from typing import Any

# ---------------------------------------------------------------------------
# Context variable — propagates safely through async coroutines.
# ---------------------------------------------------------------------------

_SESSION_ID: contextvars.ContextVar[str] = contextvars.ContextVar("session_id", default="SYSTEM")


def new_session() -> str:
    """Generate a new UUID4 session ID, set it in the current context, and return it."""
    sid = uuid.uuid4().hex[:12].upper()
    _SESSION_ID.set(sid)
    return sid


def set_session_id(sid: str) -> None:
    """Adopt an externally-provided session ID (e.g. when chaining tool calls)."""
    _SESSION_ID.set(sid)


def get_session_id() -> str:
    """Return the current session ID from the context (safe in async code)."""
    return _SESSION_ID.get()


# ---------------------------------------------------------------------------
# Logging infrastructure
# ---------------------------------------------------------------------------


class _SessionFilter(logging.Filter):
    """
    Injects ``session_id`` into every LogRecord.

    Attach this filter to handlers (not loggers) so that the session ID is
    available in the format string regardless of which logger emits the record.
    """

    def filter(self, record: logging.LogRecord) -> bool:
        record.session_id = _SESSION_ID.get()  # type: ignore[attr-defined]
        return True


class _SessionLogger:
    """
    Thin façade around :class:`logging.Logger` that automatically injects
    ``session_id`` and any caller-supplied extra fields into each record.

    All public methods mirror the standard logging API (``debug``, ``info``,
    ``warning``, ``error``, ``exception``, ``critical``).
    """

    _LOG_FORMAT = "%(asctime)s [%(levelname)-5s] [sid=%(session_id)s] [%(name)s] %(message)s"

    def __init__(self, logger: logging.Logger) -> None:
        self._logger = logger

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _inject(self, extra: dict[str, Any] | None) -> dict[str, Any]:
        """Merge caller extras with the ambient session ID."""
        base: dict[str, Any] = {"session_id": _SESSION_ID.get()}
        if extra:
            base.update(extra)
        return base

    # ------------------------------------------------------------------
    # Public logging API
    # ------------------------------------------------------------------

    def debug(
        self, msg: str, *args: Any, extra: dict[str, Any] | None = None, **kwargs: Any
    ) -> None:
        self._logger.debug(msg, *args, extra=self._inject(extra), **kwargs)

    def info(
        self, msg: str, *args: Any, extra: dict[str, Any] | None = None, **kwargs: Any
    ) -> None:
        self._logger.info(msg, *args, extra=self._inject(extra), **kwargs)

    def warning(
        self, msg: str, *args: Any, extra: dict[str, Any] | None = None, **kwargs: Any
    ) -> None:
        self._logger.warning(msg, *args, extra=self._inject(extra), **kwargs)

    def error(
        self, msg: str, *args: Any, extra: dict[str, Any] | None = None, **kwargs: Any
    ) -> None:
        self._logger.error(msg, *args, extra=self._inject(extra), **kwargs)

    def exception(
        self, msg: str, *args: Any, extra: dict[str, Any] | None = None, **kwargs: Any
    ) -> None:
        self._logger.exception(msg, *args, extra=self._inject(extra), **kwargs)

    def critical(
        self, msg: str, *args: Any, extra: dict[str, Any] | None = None, **kwargs: Any
    ) -> None:
        self._logger.critical(msg, *args, extra=self._inject(extra), **kwargs)


def get_logger(name: str) -> _SessionLogger:
    """
    Return a session-aware logger for *name*.

    Wraps the standard :func:`logging.getLogger` so that every emitted record
    automatically includes the current session ID from the async context.

    Args:
        name: Typically ``__name__`` of the calling module.

    Returns:
        A :class:`_SessionLogger` instance backed by the named stdlib logger.
    """
    return _SessionLogger(logging.getLogger(name))


# ---------------------------------------------------------------------------
# Root logging configuration (called once at server startup)
# ---------------------------------------------------------------------------

_LOG_FORMAT = "%(asctime)s [%(levelname)-5s] [sid=%(session_id)s] [%(name)s] %(message)s"
_DATE_FORMAT = "%Y-%m-%dT%H:%M:%S"


def configure_logging(level: str = "INFO") -> None:
    """
    Configure the root logger with the session-aware format and filter.

    Call this exactly **once** at application startup (before any log calls).

    Args:
        level: Logging level string (``"DEBUG"``, ``"INFO"``, ``"WARNING"``, …).
    """
    root = logging.getLogger()
    root.setLevel(level)

    # Remove any handlers added by other libraries to avoid duplicate output.
    root.handlers.clear()

    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT))
    handler.addFilter(_SessionFilter())
    root.addHandler(handler)
