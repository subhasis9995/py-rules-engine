"""
Abstract storage provider interface.

All storage backends must implement BaseStorageProvider.
This ensures the engine has NO dependency on any cloud SDK,
database driver, or file system structure. New providers
can be added by any team without touching the engine core.

Extension Guide:
    1. Subclass BaseStorageProvider.
    2. Implement `load_all()` to return all Workflow objects.
    3. Optionally implement `save()` and set `supports_write()` to True
       to enable write operations from the NLQ generation layer.
    4. Register your provider with StorageManager.
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from rules_engine.models.workflow import Workflow


class BaseStorageProvider(ABC):
    """
    Interface that all storage providers must satisfy.

    A provider is responsible for loading workflow definitions
    from a backing store (files, DB, blob storage, etc.) and
    returning them as validated Workflow Pydantic models.
    """

    @abstractmethod
    def load_all(self) -> list[Workflow]:
        """
        Load and return all available workflow definitions.

        Implementations should:
        - Parse JSON/YAML into Workflow models.
        - Validate schema (Pydantic handles this automatically).
        - Raise StorageProviderError on unrecoverable I/O errors.

        Returns:
            A list of Workflow objects. May be empty if no workflows exist.
        """

    def health_check(self) -> bool:
        """
        Check if the backing store is reachable.

        Override in providers that have connectable backends (DB, blob).
        Default: always True (for file-system providers).
        """
        return True

    # ------------------------------------------------------------------
    # Optional write interface
    # ------------------------------------------------------------------

    def supports_write(self) -> bool:
        """
        Return True if this provider supports saving workflows.

        Override together with `save()` to enable write operations.
        Callers should check this before invoking `save()`.
        """
        return False

    def save(self, workflow: Workflow, fmt: str = "json") -> str:
        """
        Persist a validated Workflow to the backing store.

        Args:
            workflow: A fully-validated Workflow Pydantic model.
            fmt:      Output format — ``"json"`` or ``"yaml"``.

        Returns:
            A string identifier for the saved artifact (file path, blob key, etc.).

        Raises:
            NotImplementedError: If this provider is read-only.
            StorageProviderError: On any I/O failure.
        """
        raise NotImplementedError(
            f"{self.provider_name} is a read-only provider and does not support save()."
        )

    @property
    def provider_name(self) -> str:
        """Human-readable name of this provider, used in logs."""
        return self.__class__.__name__
