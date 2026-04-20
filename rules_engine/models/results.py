"""
Result tree models for rule execution output.

Each rule execution produces a RuleResult.
The full engine execution produces a list of RuleResult objects for
every top-level rule in the workflow.

Design Notes:
- Results are immutable Pydantic models to prevent accidental mutation.
- Trace metadata (duration, skipped) is captured for observability.
"""

from __future__ import annotations

from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field

from rules_engine.models.workflow import Rule


class ActionResult(BaseModel):
    """Output produced by a post-rule action."""

    model_config = ConfigDict(frozen=True, populate_by_name=True)

    output: object | None = Field(
        None, alias="Output", description="The evaluated value from the action."
    )
    exception: str | None = Field(
        None,
        alias="Exception",
        description="Exception message if the action failed (OWASP-safe: no trace).",
    )
    warnings: list[str] = Field(
        default_factory=list,
        alias="Warnings",
        description="Non-fatal warnings during action execution.",
    )

    @property
    def is_success(self) -> bool:
        """True if the action executed without an error."""
        return self.exception is None


class RuleResult(BaseModel):
    """
    The evaluation result for a single rule node.

    Contains:
    - The original Rule definition.
    - Success/failure status.
    - Child results for branch nodes.
    - Timing trace for observability.
    - The action result if an action was triggered.
    """

    model_config = ConfigDict(frozen=True, populate_by_name=True)

    rule: Rule = Field(..., alias="Rule", description="The rule definition that was evaluated.")
    is_success: bool = Field(..., alias="IsSuccess", description="True if the rule passed.")
    exception_message: str | None = Field(
        None, alias="ExceptionMessage", description="Safe error message if evaluation failed."
    )
    child_results: list[RuleResult] = Field(
        default_factory=list,
        alias="ChildResults",
        description="Results from nested rules (populated for branch nodes).",
    )
    action_result: ActionResult | None = Field(
        None, alias="ActionResult", description="Action output, populated after post-evaluation."
    )
    inputs_snapshot: dict[str, object] = Field(
        default_factory=dict,
        alias="InputsSnapshot",
        description="Snapshot of named inputs at time of evaluation (for auditing).",
    )
    evaluated_at: datetime = Field(
        default_factory=lambda: datetime.now(tz=UTC),
        alias="EvaluatedAt",
        description="UTC timestamp of evaluation.",
    )
    duration_ms: float = Field(
        0.0, alias="DurationMs", description="Evaluation duration in milliseconds."
    )
    was_skipped: bool = Field(
        False,
        alias="WasSkipped",
        description="True if this rule was skipped due to short-circuit evaluation.",
    )
    warnings: list[str] = Field(
        default_factory=list, alias="Warnings", description="Non-fatal warnings during evaluation."
    )

    @property
    def rule_name(self) -> str:
        """Convenience accessor for the rule name."""
        return self.rule.rule_name

    @property
    def success_event(self) -> str | None:
        """Returns the success event if the rule passed."""
        if self.is_success:
            return self.rule.success_event
        return None

    def get_failed_rules(self) -> list[RuleResult]:
        """Recursively collect all failed rule results from this node and children."""
        failed: list[RuleResult] = []
        if not self.is_success and not self.was_skipped:
            failed.append(self)
        for child in self.child_results:
            failed.extend(child.get_failed_rules())
        return failed


# Allow self-reference
RuleResult.model_rebuild()
