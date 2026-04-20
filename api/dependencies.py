"""
FastAPI dependency providers.

Wires together:
- StorageManager (singleton per app lifetime)
- RulesEngine   (singleton per app lifetime, re-uses the same StorageManager)

Using FastAPI's dependency injection means:
- Tests can swap these out without modifying the app.
- No global mutable singletons (OWASP A6 consideration).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Annotated

from fastapi import Depends, Request

from rules_engine.config import settings
from rules_engine.core.engine import RulesEngine
from rules_engine.storage.file_system import FileStorageProvider
from rules_engine.storage.manager import StorageManager


@lru_cache(maxsize=1)
def _build_storage_manager() -> StorageManager:
    """Build and configure the StorageManager with the file provider."""
    manager = StorageManager()
    manager.register_provider(FileStorageProvider(settings.rules_dir, recursive=settings.rules_recursive))
    return manager


def get_storage_manager(request: Request) -> StorageManager:
    """Return the StorageManager stored in app.state (set by the factory)."""
    return request.app.state.storage_manager


def get_engine(
    manager: Annotated[StorageManager, Depends(get_storage_manager)],
) -> RulesEngine:
    """
    Build (or reuse) a RulesEngine tied to the current StorageManager.

    The engine is stateless — creating a new one per-request is fast
    because it wraps the shared StorageManager.
    """
    return RulesEngine(storage_manager=manager)


# Convenience: entry point for running the app directly.
def build_default_app():  # type: ignore[return]
    """Build the default app using file-based storage from settings."""
    from api.main import create_app  # noqa: PLC0415
    manager = _build_storage_manager()
    return create_app(manager)
