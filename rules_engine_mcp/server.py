"""
PyRulesEngine MCP Server
========================

Entry point for the Model Context Protocol server.  Exposes seven tools to
any MCP-compatible AI agent (Claude Desktop, Cursor, LangChain, CrewAI, …).

Architecture
------------
The server owns exactly **three shared singletons** (created once at startup):
  - ``_storage_manager``  — StorageManager with FileStorageProvider.
  - ``_engine``           — RulesEngine backed by the storage manager.
  - ``_generator``        — NLQRuleGenerator wired to the LLM backend.

Tool handlers access these via module-level getter functions (``get_engine()``,
``get_storage_manager()``, ``get_generator()``, ``get_backend()``) so tool
modules can be imported and unit-tested without triggering server startup.

Startup sequence
----------------
1. Configure structured logging (session-ID-aware format).
2. Validate settings (NLQSettings + MCPSettings) — fail fast on bad config.
3. Initialise storage, load all rule files.
4. Build NLQRuleGenerator with the configured backend.
5. Register all MCP tools and start the server.

Usage
-----
Run directly::

    python -m rules_engine_mcp.server

Or as an installed script::

    py-rules-engine-mcp
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from rules_engine.core.engine import RulesEngine
    from rules_engine.storage.manager import StorageManager
    from rules_engine_mcp.nlq.backends import AbstractLLMBackend
    from rules_engine_mcp.nlq.generator import NLQRuleGenerator

import rules_engine_mcp.state as state

def get_storage_manager() -> StorageManager:
    return state.get_storage_manager()

def get_engine() -> RulesEngine:
    return state.get_engine()

def get_generator() -> NLQRuleGenerator:
    return state.get_generator()

def get_backend() -> AbstractLLMBackend:
    return state.get_backend()


# ---------------------------------------------------------------------------
# Server construction
# ---------------------------------------------------------------------------


def _bootstrap() -> None:
    """
    One-time server bootstrap: validate config, load storage, build singletons.

    Called before the MCP event loop starts so that any misconfiguration
    (missing API key, bad rules directory) surfaces immediately on startup
    rather than on the first tool call.
    """
    import rules_engine_mcp.state as state

    from rules_engine.core.engine import RulesEngine
    from rules_engine.storage.file_system import FileStorageProvider
    from rules_engine.storage.manager import StorageManager
    from rules_engine_mcp.config import get_mcp_settings, get_nlq_settings
    from rules_engine_mcp.logging_utils import configure_logging
    from rules_engine_mcp.nlq.backends.factory import create_backend
    from rules_engine_mcp.nlq.generator import NLQRuleGenerator

    # ---- Logging -----------------------------------------------------------
    # Import rules_engine settings only for log_level — keeps config separation.
    try:
        from rules_engine.config import settings as re_settings

        log_level = re_settings.log_level
    except Exception:
        log_level = "INFO"

    configure_logging(level=log_level)

    log = __import__("rules_engine_mcp.logging_utils", fromlist=["get_logger"]).get_logger(__name__)
    log.info("PyRulesEngine MCP Server starting up...")

    # ---- Settings ----------------------------------------------------------
    try:
        nlq_settings = get_nlq_settings()
        mcp_settings = get_mcp_settings()
    except Exception as exc:
        print(f"[FATAL] Configuration error: {exc}", file=sys.stderr)
        sys.exit(1)

    log.info(
        "Configuration loaded",
        extra={
            "llm_backend": nlq_settings.llm_backend,
            "llm_model": nlq_settings.llm_model,
            "transport": mcp_settings.transport,
        },
    )

    # ---- Storage -----------------------------------------------------------
    try:
        from rules_engine.config import settings as re_settings

        rules_dir = re_settings.rules_dir
        recursive = re_settings.rules_recursive
    except Exception:
        rules_dir = Path("rules")
        recursive = True

    try:
        provider = FileStorageProvider(rules_dir, recursive=recursive)
        manager = StorageManager()
        manager.register_provider(provider)
        manager.load()
    except Exception as exc:
        print(f"[FATAL] Storage initialisation failed: {exc}", file=sys.stderr)
        sys.exit(1)

    state._storage_manager = manager
    state._engine = RulesEngine(storage_manager=manager)
    # ---- LLM Backend + Generator -------------------------------------------
    from rules_engine_mcp.nlq.backends.factory import create_backend
    backend = create_backend(nlq_settings)
    state._backend = backend
    state._generator = NLQRuleGenerator.from_settings(
        settings=nlq_settings,
        storage_manager=manager,
    )

    log.info("Bootstrap complete. All singletons ready.")


def build_mcp_server():
    """
    Construct and return the FastMCP server with all tools registered.

    This function is separated from ``_bootstrap()`` so the MCP object can be
    imported by tests without triggering the full startup sequence.
    """
    from mcp.server.fastmcp import FastMCP

    from rules_engine_mcp.tools.execute import execute_workflow
    from rules_engine_mcp.tools.explain import explain_rule
    from rules_engine_mcp.tools.generate import generate_rule_from_nlq
    from rules_engine_mcp.tools.manage import (
        get_workflow_schema,
        list_workflows,
        save_rule_to_storage,
        validate_rule,
    )

    mcp = FastMCP("PyRulesEngine")

    # Register all tools — docstrings become the MCP tool descriptions.
    mcp.tool()(generate_rule_from_nlq)
    mcp.tool()(validate_rule)
    mcp.tool()(list_workflows)
    mcp.tool()(get_workflow_schema)
    mcp.tool()(save_rule_to_storage)
    mcp.tool()(execute_workflow)
    mcp.tool()(explain_rule)

    return mcp


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def main() -> None:
    """Bootstrap the server and start the MCP event loop."""
    _bootstrap()

    from rules_engine_mcp.config import get_mcp_settings

    mcp_settings = get_mcp_settings()
    mcp = build_mcp_server()

    transport = mcp_settings.transport  # "stdio" or "sse"
    mcp.run(transport=transport)


if __name__ == "__main__":
    main()
