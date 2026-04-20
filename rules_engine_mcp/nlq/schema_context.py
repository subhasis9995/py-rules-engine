"""
Schema context builder.

Constructs the prompt context injected into the LLM system prompt:
  1. The full JSON Schema derived from the Pydantic ``Workflow`` model.
  2. Curated few-shot examples loaded from ``prompts/few_shot_examples.json``.
  3. Existing workflow names from the ``StorageManager`` (for collision awareness).

The result is cached after first build so repeated tool calls pay no extra cost.
"""

from __future__ import annotations

import functools
import json
from pathlib import Path
from typing import TYPE_CHECKING

from rules_engine.models.workflow import Workflow
from rules_engine_mcp.logging_utils import get_logger

if TYPE_CHECKING:
    from rules_engine.storage.manager import StorageManager

logger = get_logger(__name__)

_PROMPTS_DIR = Path(__file__).parent / "prompts"


class SchemaContextBuilder:
    """
    Builds and caches the schema context string injected into each LLM prompt.

    Args:
        storage_manager: Used to list existing workflow names so the LLM can
                         avoid name collisions if the caller does not supply one.
    """

    def __init__(self, storage_manager: StorageManager) -> None:
        self._storage = storage_manager
        self._few_shot_text: str = self._load_few_shot_examples()
        self._schema_json: str = self._build_schema_json()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def build_system_prompt(self) -> str:
        """
        Return the fully-rendered system prompt with schema + few-shot examples.

        Uses explicit placeholder replacement (not str.format) to avoid
        ``KeyError`` when the injected JSON schema contains bare ``{}`` tokens.
        """
        template = (_PROMPTS_DIR / "system_prompt.txt").read_text(encoding="utf-8")
        return template.replace("{schema_json}", self._schema_json).replace(
            "{few_shot_examples}", self._few_shot_text
        )

    def build_user_prompt(self, nlq: str, workflow_name: str | None) -> str:
        """
        Build the user-facing prompt for the initial generation request.

        Args:
            nlq:           The sanitised natural-language rule description.
            workflow_name: Optional explicit workflow name. If ``None``, the
                           LLM will derive one from the NLQ.
        """
        existing = self._list_existing_names()
        lines = [f"Generate a workflow for the following rule:\n\n{nlq}"]

        if workflow_name:
            lines.append(f'\nUse "WorkflowName": "{workflow_name}".')
        else:
            lines.append(
                "\nChoose a descriptive PascalCase WorkflowName derived from the description."
            )

        if existing:
            lines.append(
                f"\nExisting workflow names (avoid reusing these unless intentional): "
                f"{', '.join(existing)}."
            )

        return "\n".join(lines)

    def build_refinement_prompt(self, nlq: str, previous_json: str, errors: list[str]) -> str:
        """
        Build the user-facing prompt for a self-healing retry.

        Args:
            nlq:           Original NLQ description.
            previous_json: The JSON string that failed validation.
            errors:        List of validation error messages.
        """
        template = (_PROMPTS_DIR / "refinement_prompt.txt").read_text(encoding="utf-8")
        errors_text = "\n".join(f"- {e}" for e in errors)
        return (
            template.replace("{nlq}", nlq)
            .replace("{previous_json}", previous_json[:3000])
            .replace("{errors}", errors_text)
        )

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    @functools.cached_property  # Computed once per instance lifetime
    def _cached_system_prompt(self) -> str:
        return self.build_system_prompt()

    def _list_existing_names(self) -> list[str]:
        """Fetch workflow names from storage; silently return empty list on error."""
        try:
            return [w["name"] for w in self._storage.list_workflows()]
        except Exception:
            return []

    @staticmethod
    def _build_schema_json() -> str:
        """
        Derive a compact JSON Schema from the Pydantic Workflow model and
        return it as a formatted JSON string ready for prompt injection.
        """
        schema = Workflow.model_json_schema()
        return json.dumps(schema, indent=2)

    @staticmethod
    def _load_few_shot_examples() -> str:
        """Load few-shot examples and format them as inline JSON with NLQ labels."""
        path = _PROMPTS_DIR / "few_shot_examples.json"
        examples: list[dict] = json.loads(path.read_text(encoding="utf-8"))

        lines: list[str] = []
        for i, ex in enumerate(examples, start=1):
            lines.append(f"### Example {i}")
            lines.append(f'NLQ: "{ex["nlq"]}"')
            lines.append("Output:")
            lines.append(json.dumps(ex["workflow"], indent=2))
            lines.append("")

        return "\n".join(lines)
