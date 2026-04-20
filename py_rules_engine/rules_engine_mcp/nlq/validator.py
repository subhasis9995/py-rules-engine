"""
Workflow validator — post-LLM schema enforcement.

Parses a raw JSON string from the LLM into validated ``Workflow`` Pydantic
models.  On failure, returns structured ``ValidationFailure`` objects that
are fed back to the LLM for self-healing.

OWASP A8 (Insecure Deserialization):
- ``json.loads()`` is used (not ``eval`` or ``pickle``).
- Pydantic's ``extra='forbid'`` on all models rejects unknown fields.
- The raw LLM output is length-bounded before parsing.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

import celpy
from pydantic import ValidationError

from rules_engine.models.workflow import Rule, Workflow
from rules_engine_mcp.logging_utils import get_logger

logger = get_logger(__name__)

# Absolute upper-bound on the JSON string we'll attempt to parse.
# Prevents parsing pathologically large LLM responses (OWASP A1 / DoS).
_MAX_RESPONSE_BYTES = 512 * 1024  # 512 KB


@dataclass(frozen=True, slots=True)
class ValidationSuccess:
    """The LLM output parsed and validated without errors."""

    workflows: list[Workflow]


@dataclass(frozen=True, slots=True)
class ValidationFailure:
    """The LLM output failed to parse or failed Pydantic schema validation."""

    errors: list[str]
    raw_text: str = field(repr=False)


ValidationOutcome = ValidationSuccess | ValidationFailure


class WorkflowValidator:
    """
    Converts a raw LLM response string into validated ``Workflow`` models.

    The validator is stateless; a single instance may be reused across
    many concurrent requests.
    """

    def validate(self, raw_text: str) -> ValidationOutcome:
        """
        Attempt to parse and validate *raw_text* as a JSON workflow array.

        Args:
            raw_text: The raw string returned by the LLM backend.

        Returns:
            :class:`ValidationSuccess` containing the parsed workflows, or
            :class:`ValidationFailure` with a list of human-readable error
            messages suitable for re-injection into the refinement prompt.
        """
        # 1. Bound the response size (OWASP A1 / DoS protection).
        if len(raw_text.encode("utf-8")) > _MAX_RESPONSE_BYTES:
            logger.warning(
                "LLM response exceeds maximum allowed size — truncated before parsing.",
                extra={"response_bytes": len(raw_text.encode())},
            )
            return ValidationFailure(
                errors=["Response exceeded the maximum allowed size."],
                raw_text=raw_text[:500],
            )

        # 2. Strip common LLM artefacts (markdown fences, BOM, whitespace).
        cleaned = _strip_fences(raw_text)

        # 3. JSON parse.
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError as exc:
            logger.debug(
                "JSON parse error",
                extra={"error": str(exc)[:200], "raw_preview": cleaned[:200]},
            )
            return ValidationFailure(
                errors=[f"Invalid JSON: {exc.msg} at line {exc.lineno}, col {exc.colno}."],
                raw_text=cleaned,
            )

        # 4. Ensure top-level is a list.
        if isinstance(data, dict):
            data = [data]  # single workflow without wrapping array
        if not isinstance(data, list):
            return ValidationFailure(
                errors=["Output must be a JSON array of workflow objects."],
                raw_text=cleaned,
            )

        # 5. Validate each element against the Pydantic Workflow model.
        workflows: list[Workflow] = []
        errors: list[str] = []
        for idx, item in enumerate(data):
            if not isinstance(item, dict):
                errors.append(f"Item at index {idx} is not a JSON object.")
                continue
            try:
                workflows.append(Workflow.model_validate(item))
            except ValidationError as exc:
                for e in exc.errors():
                    loc = " → ".join(str(p) for p in e["loc"])
                    errors.append(f"[workflow[{idx}].{loc}] {e['msg']}")

        # 6. Validate CEL syntax for parsed workflows.
        if not errors:
            env = celpy.Environment()
            for idx, workflow in enumerate(workflows):
                _validate_cel_expressions(env, workflow, errors, base_path=f"workflow[{idx}]")

        if errors:
            logger.debug(
                "Pydantic validation failed",
                extra={"error_count": len(errors), "errors_preview": errors[:3]},
            )
            return ValidationFailure(errors=errors, raw_text=cleaned)

        logger.debug(
            "Validation successful",
            extra={"workflow_count": len(workflows)},
        )
        return ValidationSuccess(workflows=workflows)


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _strip_fences(text: str) -> str:
    """
    Remove markdown code fences that some LLMs prepend/append even in
    JSON mode:  ```json ... ```  or  ``` ... ```
    """
    stripped = text.strip()
    if stripped.startswith("```"):
        # Drop the fence opening line and the closing fence.
        lines = stripped.splitlines()
        # Remove first line (```json or ```) and last line (```)
        inner_lines = lines[1:]
        if inner_lines and inner_lines[-1].strip() == "```":
            inner_lines = inner_lines[:-1]
        stripped = "\n".join(inner_lines).strip()
    return stripped

def _validate_cel_expressions(env: celpy.Environment, workflow: Workflow, errors: list[str], base_path: str) -> None:
    """Recursively find and validate all CEL expressions for syntax errors."""
    def visit_rule(rule: Rule, path: str) -> None:
        if rule.expression:
            try:
                env.compile(rule.expression)
            except celpy.CELParseError as exc:
                errors.append(f"[{path}] CEL Syntax Error in expression '{rule.expression}': {exc}")

        for i, child in enumerate(rule.rules):
            visit_rule(child, f"{path}.Rules[{i}]")

        if rule.switch_branches:
            for branch_key, branch_rules in rule.switch_branches.items():
                for i, child in enumerate(branch_rules):
                    visit_rule(child, f"{path}.SwitchBranches[{branch_key}][{i}]")

    for i, rule in enumerate(workflow.rules):
        visit_rule(rule, f"{base_path}.Rules[{i}]")
