"""
rules_engine_mcp
================

MCP (Model Context Protocol) server for PyRulesEngine.

Exposes natural-language rule generation, workflow management, execution,
and plain-English explanation as MCP tools consumable by any MCP-compatible
AI agent (Claude Desktop, Cursor, LangChain, CrewAI, AutoGen, …).

The NLQ translation layer lives in ``rules_engine_mcp.nlq`` as an internal
subpackage; it is intentionally not exposed as a separate distribution.
"""

__version__ = "1.0.0"
