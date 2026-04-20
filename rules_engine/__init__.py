"""
rules_engine package.

Exposes the public interface of the Rules Engine:
- RulesEngine: main engine class
- StorageManager: manages storage providers
- register_action: decorator for custom actions
"""

from rules_engine.actions.base import register_action
from rules_engine.core.engine import RulesEngine
from rules_engine.storage.manager import StorageManager

__all__ = ["RulesEngine", "StorageManager", "register_action"]
__version__ = "1.0.0"
