"""
Pydantic response models for all MCP tools.

These models define the *contract* returned to the calling agent.
Using explicit models (rather than raw dicts) prevents accidental
data leakage and makes tool contracts self-documenting.

OWASP A3 — Sensitive Data Exposure:
  No model exposes internal file paths, stack traces, or LLM API keys.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class _BaseResponse(BaseModel):
    """Common base: forbid extra fields and make all instances immutable."""

    model_config = ConfigDict(extra="forbid", frozen=True)


# ---------------------------------------------------------------------------
# generate_rule_from_nlq
# ---------------------------------------------------------------------------


class GenerationResult(_BaseResponse):
    """Outcome of a successful NLQ → rule generation request."""

    session_id: str = Field(..., description="Unique ID for this generation session.")
    workflow_name: str = Field(..., description="Name of the generated workflow.")
    version: str = Field(..., description="SemVer of the generated workflow.")
    storage_path: str = Field(
        ...,
        description="Relative storage path / identifier where the rule was saved.",
    )
    fmt: str = Field(..., description="File format used: 'json' or 'yaml'.")
    retries_used: int = Field(
        default=0,
        description="Number of self-healing retries performed (0 = first attempt succeeded).",
    )
    warnings: list[str] = Field(
        default_factory=list,
        description="Non-fatal warnings surfaced during generation (empty = clean).",
    )


# ---------------------------------------------------------------------------
# validate_rule
# ---------------------------------------------------------------------------


class ValidationResult(_BaseResponse):
    """Result of a workflow schema validation check."""

    session_id: str
    is_valid: bool
    errors: list[str] = Field(
        default_factory=list,
        description="Pydantic validation error messages (empty when is_valid=True).",
    )


# ---------------------------------------------------------------------------
# list_workflows
# ---------------------------------------------------------------------------


class WorkflowSummary(_BaseResponse):
    """Summary entry for a single workflow in storage."""

    name: str
    versions: list[str]


class WorkflowListResult(_BaseResponse):
    """Outcome of list_workflows tool."""

    session_id: str
    workflows: list[WorkflowSummary]
    total: int


# ---------------------------------------------------------------------------
# get_workflow_schema
# ---------------------------------------------------------------------------


class SchemaResult(_BaseResponse):
    """JSON Schema for the Workflow model."""

    session_id: str
    schema_: dict[str, Any] = Field(..., alias="schema")

    model_config = ConfigDict(extra="forbid", frozen=True, populate_by_name=True)


# ---------------------------------------------------------------------------
# save_rule_to_storage
# ---------------------------------------------------------------------------


class SaveResult(_BaseResponse):
    """Outcome of explicitly saving a workflow dict to storage."""

    session_id: str
    workflow_name: str
    version: str
    storage_path: str


# ---------------------------------------------------------------------------
# execute_workflow
# ---------------------------------------------------------------------------


class RuleExecutionDetail(_BaseResponse):
    """Per-rule execution detail (mirrors RuleResult without internals)."""

    rule_name: str
    is_success: bool
    was_skipped: bool
    success_event: str | None = None
    exception_message: str | None = None
    duration_ms: float
    action_output: Any | None = None
    child_results: list[RuleExecutionDetail] = Field(default_factory=list)


class ExecutionResult(_BaseResponse):
    """Outcome of executing a workflow against input data."""

    session_id: str
    workflow_name: str
    version_used: str
    results: list[RuleExecutionDetail]
    total_rules_evaluated: int
    total_duration_ms: float


# ---------------------------------------------------------------------------
# explain_rule
# ---------------------------------------------------------------------------


class ExplainResult(_BaseResponse):
    """Plain-English explanation of a stored workflow."""

    session_id: str
    workflow_name: str
    version: str
    explanation: str


# ---------------------------------------------------------------------------
# Error envelope (returned when a tool call fails gracefully)
# ---------------------------------------------------------------------------


class ToolError(_BaseResponse):
    """Structured error returned instead of raising an exception from a tool."""

    session_id: str
    error_code: str
    message: str
