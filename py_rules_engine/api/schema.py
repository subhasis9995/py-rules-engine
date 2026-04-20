"""
Request and response Pydantic models for the API layer.

Separate from domain models to:
1. Control what is exposed publicly vs. stored internally.
2. Allow the API contract to evolve independently of the core.
3. Validate and sanitize ALL user-supplied input before it reaches the engine.

OWASP A1: All input fields are strictly typed and bounded.
"""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ExecuteRequest(BaseModel):
    """Body for executing a workflow or rule."""

    model_config = ConfigDict(extra="forbid")

    inputs: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "Named inputs for the rule evaluation. "
            "Keys become identifiers in the expression (e.g. 'input1', 'order')."
        ),
        max_length=50,   # Max number of distinct input keys
    )


class RuleResultDto(BaseModel):
    """Serializable representation of a single rule evaluation result."""

    model_config = ConfigDict(extra="forbid")

    rule_name: str
    is_success: bool
    was_skipped: bool = False
    success_event: str | None = None
    exception_message: str | None = None
    duration_ms: float = 0.0
    action_result: dict[str, Any] | None = None
    child_results: list["RuleResultDto"] = Field(default_factory=list)


RuleResultDto.model_rebuild()


class ExecuteResponse(BaseModel):
    """Response returned by execution endpoints."""

    correlation_id: str = Field(description="Unique ID for this execution, used for log tracing.")
    workflow_name: str
    results: list[dict[str, Any]] = Field(
        default_factory=list,
        description="Serialized RuleResult tree for each top-level rule.",
    )


class WorkflowSummary(BaseModel):
    """Summary entry for the /workflows list."""

    name: str
    versions: list[str]


class WorkflowListResponse(BaseModel):
    """Response for the workflow listing endpoint."""

    workflows: list[dict[str, Any]]


class HealthResponse(BaseModel):
    """Response for the /health endpoint."""

    status: str = Field(description="'healthy' or 'degraded'.")
    providers: dict[str, bool] = Field(
        default_factory=dict,
        description="Health status of each registered storage provider.",
    )


class ReloadResponse(BaseModel):
    """Response for the /admin/reload endpoint."""

    total_loaded: int = Field(description="Total number of workflow versions loaded.")
    message: str = "Workflows reloaded successfully."
