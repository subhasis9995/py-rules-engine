"""
MCP Tool: explain_rule

Converts a stored workflow into a plain-English description suitable
for non-technical business stakeholders.
"""

from __future__ import annotations

from rules_engine_mcp.exceptions import LLMBackendError
from rules_engine_mcp.logging_utils import get_logger, new_session
from rules_engine_mcp.models import ExplainResult, ToolError
from rules_engine_mcp.nlq.explainer import RuleExplainer
from rules_engine_mcp.state import get_backend, get_storage_manager

logger = get_logger(__name__)


async def explain_rule(
    workflow_name: str,
    version: str | None = None,
) -> dict:
    """
    Generate a plain-English explanation of a stored workflow.

    Retrieves the workflow from storage and uses the configured LLM to
    describe what each rule does in business terms.

    Args:
        workflow_name: Name of the workflow to explain.
        version:       Optional SemVer string. Defaults to the latest version.

    Returns:
        An :class:`ExplainResult` dict containing the plain-English explanation.
    """
    sid = new_session()
    logger.info(
        "Tool invoked: explain_rule",
        extra={"workflow_name": workflow_name, "version": version or "latest"},
    )

    manager = get_storage_manager()
    backend = get_backend()

    # Fetch the workflow.
    workflow = manager.get_workflow(workflow_name, version)
    if workflow is None:
        logger.warning("Workflow not found for explain: %s", workflow_name)
        return ToolError(
            session_id=sid,
            error_code="RE_101",
            message=f"Workflow '{workflow_name}' was not found.",
        ).model_dump()

    explainer = RuleExplainer(backend=backend)

    try:
        explanation = await explainer.explain(workflow, session_id=sid)
    except LLMBackendError as exc:
        logger.error("LLM backend failed during explain: %s", exc.message)
        return ToolError(
            session_id=sid,
            error_code=exc.code,
            message=exc.message,
        ).model_dump()
    except Exception:
        logger.exception("Unexpected error in explain_rule")
        return ToolError(
            session_id=sid,
            error_code="MCP_000",
            message="An unexpected error occurred.",
        ).model_dump()

    result = ExplainResult(
        session_id=sid,
        workflow_name=workflow.workflow_name,
        version=workflow.version,
        explanation=explanation,
    )

    logger.info(
        "Tool completed: explain_rule",
        extra={"workflow_name": workflow_name, "explanation_length": len(explanation)},
    )
    return result.model_dump()
