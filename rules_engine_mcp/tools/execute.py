"""
MCP Tool: execute_workflow

Runs a named workflow against caller-supplied input data and returns
per-rule execution results.

This tool bridges the NLQ generation layer to the existing RulesEngine
execution core, allowing an agent to generate a rule and immediately
test it in the same conversation.
"""

from __future__ import annotations

import time
from typing import Any

from rules_engine.exceptions import RulesEngineError, WorkflowNotFoundError
from rules_engine_mcp.logging_utils import get_logger, new_session
from rules_engine_mcp.models import ExecutionResult, RuleExecutionDetail, ToolError
from rules_engine_mcp.state import get_engine, get_storage_manager

logger = get_logger(__name__)


async def execute_workflow(
    workflow_name: str,
    inputs: dict[str, Any],
    version: str | None = None,
) -> dict:
    """
    Execute a workflow against the provided input data.

    Useful for testing a workflow immediately after generating it with
    ``generate_rule_from_nlq``.

    Args:
        workflow_name: Name of the workflow to execute (must exist in storage).
        inputs:        Named input dictionary. Keys are input aliases
                       (e.g. ``"input1"``), values are objects with rule
                       expression fields.
        version:       Optional SemVer string. Defaults to the latest version.

    Returns:
        An :class:`ExecutionResult` dict with per-rule results and timing info.
    """
    sid = new_session()
    logger.info(
        "Tool invoked: execute_workflow",
        extra={
            "workflow_name": workflow_name,
            "version": version or "latest",
            "input_keys": list(inputs.keys()),
        },
    )

    engine = get_engine()
    start = time.perf_counter()

    try:
        raw_results = await engine.execute_all_rules_async(
            workflow_name=workflow_name,
            named_inputs=inputs,
            version=version,
        )
    except WorkflowNotFoundError as exc:
        logger.warning("Workflow not found: %s", workflow_name)
        return ToolError(session_id=sid, error_code="RE_101", message=exc.message).model_dump()
    except RulesEngineError as exc:
        logger.error("Engine error: %s", exc.message, extra={"error_code": exc.code})
        return ToolError(session_id=sid, error_code=exc.code, message=exc.message).model_dump()
    except Exception:
        logger.exception("Unexpected error in execute_workflow")
        return ToolError(
            session_id=sid,
            error_code="MCP_000",
            message="An unexpected error occurred during execution.",
        ).model_dump()

    total_ms = (time.perf_counter() - start) * 1000

    # Determine which version was actually used.

    manager = get_storage_manager()
    wf = manager.get_workflow(workflow_name, version)
    version_used = wf.version if wf else (version or "unknown")

    rule_details = [_map_result(r) for r in raw_results]
    result = ExecutionResult(
        session_id=sid,
        workflow_name=workflow_name,
        version_used=version_used,
        results=rule_details,
        total_rules_evaluated=len(raw_results),
        total_duration_ms=round(total_ms, 3),
    )

    logger.info(
        "Tool completed: execute_workflow",
        extra={
            "workflow_name": workflow_name,
            "rules_evaluated": len(raw_results),
            "total_ms": round(total_ms, 1),
        },
    )
    return result.model_dump()


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _map_result(result: Any) -> RuleExecutionDetail:
    """Recursively convert a RuleResult into a serialisable RuleExecutionDetail."""
    action_output = None
    if result.action_result and result.action_result.output is not None:
        action_output = result.action_result.output

    return RuleExecutionDetail(
        rule_name=result.rule_name,
        is_success=result.is_success,
        was_skipped=result.was_skipped,
        success_event=result.success_event,
        exception_message=result.exception_message,
        duration_ms=round(result.duration_ms, 3),
        action_output=action_output,
        child_results=[_map_result(c) for c in result.child_results],
    )
