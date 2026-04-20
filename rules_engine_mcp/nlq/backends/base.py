"""
Abstract LLM backend base class.

Extracted to its own module so tests can import just the abstract without
pulling in any cloud SDK dependency.
"""

from rules_engine_mcp.nlq.backends import AbstractLLMBackend

__all__ = ["AbstractLLMBackend"]
