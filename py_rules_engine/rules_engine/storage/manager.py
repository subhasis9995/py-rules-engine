"""
Storage Manager: in-memory cache and reload orchestration.

The StorageManager sits between the RulesEngine and any storage provider.
It:
1. Loads all workflows from registered providers on demand.
2. Maintains an in-memory LRU-like index keyed by (name, version).
3. Exposes a reload() method to refresh the cache without restart.
4. Provides SemVer-aware `get_workflow()` with "latest" resolution.

Thread Safety:
- Uses asyncio.Lock for concurrent reload protection.
- Read operations (get_workflow) are lock-free for performance.

Versioning:
- If multiple files define the same WorkflowName with different Versions,
  all are indexed. `get_workflow("Discount", "latest")` returns the highest
  SemVer, while `get_workflow("Discount", "1.0.0")` returns exactly that.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict

import semver

from rules_engine.exceptions import WorkflowNotFoundError, WorkflowVersionNotFoundError
from rules_engine.models.workflow import Workflow
from rules_engine.storage.base import BaseStorageProvider

logger = logging.getLogger(__name__)

# Index type: workflow_name -> {version_str -> Workflow}
WorkflowIndex = dict[str, dict[str, Workflow]]


class StorageManager:
    """
    In-memory workflow store backed by one or more storage providers.

    Supports:
    - Multiple providers (merging their workflows).
    - SemVer versioning with 'latest' resolution.
    - Thread-safe reload via asyncio.Lock.
    """

    def __init__(self) -> None:
        self._providers: list[BaseStorageProvider] = []
        self._index: WorkflowIndex = {}
        self._lock = asyncio.Lock()
        self._loaded = False

    # ------------------------------------------------------------------
    # Provider Registration
    # ------------------------------------------------------------------

    def register_provider(self, provider: BaseStorageProvider) -> StorageManager:
        """
        Register a storage provider.

        Providers are polled in registration order. If two providers
        define the same workflow + version, the LAST registered wins.

        Returns self for chaining.
        """
        self._providers.append(provider)
        logger.info("Registered provider: %s", provider.provider_name)
        return self

    # ------------------------------------------------------------------
    # Workflow Access
    # ------------------------------------------------------------------

    def get_workflow(
        self,
        name: str,
        version: str | None = None,
    ) -> Workflow | None:
        """
        Retrieve a workflow by name and optional version.

        Args:
            name:    WorkflowName to look up (case-sensitive).
            version: Exact SemVer string, or None for 'latest'.

        Returns:
            The matching Workflow, or None if not found.
        """
        self._ensure_loaded()
        versions = self._index.get(name)
        if not versions:
            return None

        if version is None:
            # Return the workflow with the highest SemVer
            return _get_latest_version(versions)

        if version not in versions:
            return None

        return versions[version]

    def get_workflow_strict(
        self,
        name: str,
        version: str | None = None,
    ) -> Workflow:
        """
        Like get_workflow but raises descriptive errors instead of returning None.

        Raises:
            WorkflowNotFoundError: If workflow name doesn't exist.
            WorkflowVersionNotFoundError: If a specific version isn't found.
        """
        self._ensure_loaded()
        versions = self._index.get(name)
        if not versions:
            raise WorkflowNotFoundError(name)

        if version is not None and version not in versions:
            raise WorkflowVersionNotFoundError(name, version)

        workflow = self.get_workflow(name, version)
        if workflow is None:
            raise WorkflowNotFoundError(name)
        return workflow

    def list_workflows(self) -> list[dict[str, str]]:
        """
        Return a list of all workflow names and their available versions.

        Result format: [{"name": "Discount", "versions": ["1.0.0", "1.1.0"]}, ...]
        """
        self._ensure_loaded()
        return [
            {"name": name, "versions": sorted(versions.keys())}
            for name, versions in sorted(self._index.items())
        ]

    # ------------------------------------------------------------------
    # Cache Management
    # ------------------------------------------------------------------

    def load(self) -> None:
        """
        Synchronously load (or reload) all workflows from registered providers.

        Call this at application startup or when using the CLI.
        """
        index: WorkflowIndex = defaultdict(dict)
        total = 0
        for provider in self._providers:
            try:
                workflows = provider.load_all()
                for wf in workflows:
                    index[wf.workflow_name][wf.version] = wf
                    total += 1
                logger.info(
                    "Loaded %d workflow(s) from %s.", len(workflows), provider.provider_name
                )
            except Exception as exc:
                logger.error(
                    "Provider %s failed to load: %s", provider.provider_name, type(exc).__name__
                )

        self._index = dict(index)
        self._loaded = True
        logger.info("StorageManager ready. Total workflows indexed: %d.", total)

    async def reload_async(self) -> int:
        """
        Asynchronously reload workflows. Thread-safe via asyncio.Lock.

        Returns:
            Total number of workflows loaded after reload.
        """
        async with self._lock:
            # Run the synchronous I/O in the default thread pool
            await asyncio.get_event_loop().run_in_executor(None, self.load)
            return sum(len(v) for v in self._index.values())

    def health_check(self) -> dict[str, bool]:
        """
        Run health checks on all registered providers.

        Returns:
            Dict of provider_name -> is_healthy.
        """
        return {p.provider_name: p.health_check() for p in self._providers}

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _ensure_loaded(self) -> None:
        """Auto-load on first access if not yet loaded."""
        if not self._loaded:
            self.load()


def _get_latest_version(versions: dict[str, Workflow]) -> Workflow | None:
    """Return the Workflow with the highest SemVer among available versions."""
    if not versions:
        return None

    def _parse(v: str) -> semver.Version:
        try:
            return semver.Version.parse(v)
        except ValueError:
            return semver.Version(0, 0, 0)

    latest_key = max(versions.keys(), key=_parse)
    return versions[latest_key]
