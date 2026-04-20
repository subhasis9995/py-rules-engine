from __future__ import annotations
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from rules_engine.core.engine import RulesEngine
    from rules_engine.storage.manager import StorageManager
    from rules_engine_mcp.nlq.backends import AbstractLLMBackend
    from rules_engine_mcp.nlq.generator import NLQRuleGenerator

# ---------------------------------------------------------------------------
# Singletons (populated at startup by server.py)
# ---------------------------------------------------------------------------

_storage_manager: StorageManager | None = None
_engine: RulesEngine | None = None
_generator: NLQRuleGenerator | None = None
_backend: AbstractLLMBackend | None = None

def get_storage_manager() -> StorageManager:
    if _storage_manager is None:
        raise RuntimeError("StorageManager not initialised.")
    return _storage_manager

def get_engine() -> RulesEngine:
    if _engine is None:
        raise RuntimeError("RulesEngine not initialised.")
    return _engine

def get_generator() -> NLQRuleGenerator:
    if _generator is None:
        raise RuntimeError("NLQRuleGenerator not initialised.")
    return _generator

def get_backend() -> AbstractLLMBackend:
    if _backend is None:
        raise RuntimeError("LLM backend not initialised.")
    return _backend
