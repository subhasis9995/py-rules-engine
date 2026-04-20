"""
File-system storage provider for PyRulesEngine.

Scans a directory for *.json and *.yaml rule files.
Each file must contain a single Workflow object or a list of Workflow objects.

Directory Layout:
    rules/
    ├── discount.json         # Single workflow
    ├── shipping.yaml         # Single workflow
    └── pricing/
        └── regional_v2.json  # Nested directories supported

OWASP Notes (A5 - Path Traversal):
- The base directory is resolved at construction time.
- All discovered paths are checked against the resolved base to
  prevent directory traversal via symlinks or relative paths.
- File sizes are bounded to prevent memory exhaustion.

Versioning:
- Supports the `Version` field in workflow JSON.
- When multiple files define the same WorkflowName with different Version
  values, all are indexed. StorageManager selects by SemVer constraint.
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from pathlib import Path

import yaml

from rules_engine.exceptions import StorageProviderError
from rules_engine.models.workflow import Workflow
from rules_engine.storage.base import BaseStorageProvider

logger = logging.getLogger(__name__)

# OWASP A5 / DoS: Do not load files larger than this limit.
MAX_FILE_SIZE_BYTES: int = 5 * 1024 * 1024  # 5 MB


class FileStorageProvider(BaseStorageProvider):
    """
    Loads rule workflows from JSON and YAML files on the file system.

    Args:
        rules_directory: Path to the directory containing rule files.
        recursive:       If True, scans sub-directories recursively.
    """

    def __init__(self, rules_directory: str | Path, *, recursive: bool = True) -> None:
        self._base_dir: Path = Path(rules_directory).resolve()
        self._recursive = recursive

        if not self._base_dir.exists():
            raise StorageProviderError(f"Rules directory does not exist: {self._base_dir}")
        if not self._base_dir.is_dir():
            raise StorageProviderError(f"Provided path is not a directory: {self._base_dir}")

        logger.info(
            "FileStorageProvider initialized. base_dir=%s recursive=%s",
            self._base_dir,
            recursive,
        )

    @property
    def provider_name(self) -> str:
        return f"FileStorageProvider({self._base_dir})"

    # ------------------------------------------------------------------
    # Read interface
    # ------------------------------------------------------------------

    def load_all(self) -> list[Workflow]:
        """Scan the base directory and load all valid workflow files."""
        pattern = "**/*.json" if self._recursive else "*.json"
        yaml_pattern = "**/*.yaml" if self._recursive else "*.yaml"
        yml_pattern = "**/*.yml" if self._recursive else "*.yml"

        files: list[Path] = [
            *self._base_dir.glob(pattern),
            *self._base_dir.glob(yaml_pattern),
            *self._base_dir.glob(yml_pattern),
        ]

        workflows: list[Workflow] = []
        for file_path in sorted(files):
            try:
                loaded = self._load_file(file_path)
                workflows.extend(loaded)
            except (StorageProviderError, Exception) as exc:
                # Log and skip bad files; do not crash the full load.
                logger.warning("Skipping '%s': %s", file_path.name, exc)

        logger.info("Loaded %d workflow(s) from %s.", len(workflows), self._base_dir)
        return workflows

    # ------------------------------------------------------------------
    # Write interface
    # ------------------------------------------------------------------

    def supports_write(self) -> bool:
        """This provider supports writing workflows to the file system."""
        return True

    def save(self, workflow: Workflow, fmt: str = "json") -> str:
        """
        Persist a validated Workflow to a file inside the base directory.

        The output filename is derived from WorkflowName + Version, with any
        unsafe characters replaced so the result is a valid, portable filename.

        Atomicity: content is written to a temporary file in the same directory
        first, then renamed via ``os.replace()`` — which is atomic on POSIX and
        best-effort atomic on Windows (same-volume rename).

        OWASP A5: The final resolved path is re-checked against the base_dir
        to prevent path traversal attacks via crafted workflow names.

        Args:
            workflow: A fully-validated Workflow Pydantic model.
            fmt:      ``"json"`` (default) or ``"yaml"``.

        Returns:
            The absolute path of the written file as a string.

        Raises:
            StorageProviderError: On any I/O or serialisation failure.
            ValueError: If ``fmt`` is not ``"json"`` or ``"yaml"``.
        """
        if fmt not in ("json", "yaml"):
            raise ValueError(f"Unsupported format '{fmt}'. Must be 'json' or 'yaml'.")

        filename = self._build_filename(workflow.workflow_name, workflow.version, fmt)
        target_path = self._base_dir / filename

        # OWASP A5: re-verify the resolved path is within the base directory.
        self._assert_safe_path(target_path)

        content: str = self._serialise(workflow, fmt)

        try:
            # Write to a sibling temp file first, then atomically rename.
            fd, tmp_path = tempfile.mkstemp(dir=self._base_dir, suffix=f".{fmt}.tmp", prefix="_re_")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
                    tmp_file.write(content)
                os.replace(tmp_path, target_path)
            except Exception:
                # Clean up the orphaned temp file on any failure.
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
                raise
        except OSError as exc:
            raise StorageProviderError(
                f"Failed to write workflow '{workflow.workflow_name}': {exc.strerror}"
            ) from exc

        logger.info(
            "Workflow '%s' v%s saved to '%s'.",
            workflow.workflow_name,
            workflow.version,
            filename,
        )
        return str(target_path)

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _load_file(self, file_path: Path) -> list[Workflow]:
        """
        Load and parse a single file into Workflow objects.

        OWASP A5: Validate path is within the base directory.
        OWASP A1: Validate file size before reading.
        """
        self._assert_safe_path(file_path)

        size = file_path.stat().st_size
        if size > MAX_FILE_SIZE_BYTES:
            raise StorageProviderError(
                f"File '{file_path.name}' exceeds the maximum size of "
                f"{MAX_FILE_SIZE_BYTES // 1024} KB."
            )

        try:
            raw_text = file_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise StorageProviderError(f"Cannot read file '{file_path.name}'.") from exc

        data = self._parse_content(raw_text, file_path.suffix)
        return self._to_workflows(data, file_path.name)

    def _assert_safe_path(self, file_path: Path) -> None:
        """
        OWASP A5 - Path Traversal protection.

        Ensure the resolved file path is still under the base directory.
        """
        try:
            resolved = file_path.resolve()
            resolved.relative_to(self._base_dir)
        except ValueError:
            raise StorageProviderError(
                f"Path traversal detected: '{file_path}' is outside the rules directory."
            ) from None

    @staticmethod
    def _parse_content(text: str, suffix: str) -> dict | list:
        """Parse JSON or YAML content into a Python object."""
        try:
            if suffix == ".json":
                return json.loads(text)
            return yaml.safe_load(text)  # safe_load prevents arbitrary Python execution
        except (json.JSONDecodeError, yaml.YAMLError) as exc:
            raise StorageProviderError(f"Parse error: {exc}") from exc

    @staticmethod
    def _to_workflows(data: dict | list, filename: str) -> list[Workflow]:
        """
        Convert raw parsed data (dict or list) into validated Workflow models.

        A file may contain either a single workflow dict or a list of them.
        """
        items = data if isinstance(data, list) else [data]
        workflows: list[Workflow] = []
        for item in items:
            if not isinstance(item, dict):
                logger.warning("Skipping non-dict entry in '%s'.", filename)
                continue
            try:
                workflow = Workflow.model_validate(item)
                workflows.append(workflow)
            except Exception as exc:
                logger.warning("Skipping invalid workflow in '%s': %s", filename, str(exc)[:200])
        return workflows

    @staticmethod
    def _build_filename(workflow_name: str, version: str, fmt: str) -> str:
        """
        Derive a safe, portable filename from the workflow name and version.

        Replaces any character that is not alphanumeric, hyphen, underscore,
        or dot with an underscore to prevent path traversal and filesystem
        incompatibilities (OWASP A5).

        Example:
            ``_build_filename("Discount Workflow", "1.0.0", "json")``
            → ``"Discount_Workflow_1.0.0.json"``
        """
        safe_name = re.sub(r"[^\w\-.]", "_", workflow_name)
        safe_version = re.sub(r"[^\w\-.]", "_", version)
        return f"{safe_name}_{safe_version}.{fmt}"

    @staticmethod
    def _serialise(workflow: Workflow, fmt: str) -> str:
        """
        Serialise a Workflow model to a JSON or YAML string.

        Uses Pydantic's ``by_alias=True`` so the output uses the canonical
        field names expected by the engine schema (e.g. ``WorkflowName``
        rather than ``workflow_name``).
        """
        data = workflow.model_dump(by_alias=True, mode="json", exclude_none=True)
        # Engine files contain a list of workflow objects at the top level.
        payload = [data]
        if fmt == "yaml":
            return yaml.dump(payload, allow_unicode=True, sort_keys=False)
        return json.dumps(payload, indent=2, ensure_ascii=False)
