"""
MCP Tool: generate_rule_from_nlq

Converts a natural-language rule description into a validated workflow file
that is immediately saved to the configured storage backend.

Session lifecycle:
  1. A new session ID is generated at the entry point.
  2. set_session_id() injects it into the async context.
  3. All downstream log calls — generator, backend, validator, storage —
     automatically include the same session ID without explicit passing.
"""

from __future__ import annotations

from rules_engine_mcp.exceptions import MCPRulesEngineError
from rules_engine_mcp.logging_utils import get_logger, new_session
from rules_engine_mcp.models import GenerationResult, ToolError
from rules_engine_mcp.state import get_generator

logger = get_logger(__name__)


async def generate_rule_from_nlq(
    nlq: str,
    workflow_name: str | None = None,
    storage_format: str = "yaml",
) -> dict:
    """
    Generate a validated rule workflow from a natural language description.

    Converts the NLQ into a JSON/YAML workflow file compatible with
    PyRulesEngine and saves it to the configured storage backend.

    Args:
        nlq:            Natural-language description of the business rule.
                        Example: "Give a 10% discount to VIP customers who
                        spend over $100."
        workflow_name:  Optional explicit workflow name (PascalCase).
                        If omitted, a name is inferred from the description.
        storage_format: Output file format — ``"yaml"`` (default) or ``"json"``.

    Returns:
        A :class:`GenerationResult` dict with the workflow name, version,
        storage path, retries used, and any non-fatal warnings.
    """
    sid = new_session()
    logger.info(
        "Tool invoked: generate_rule_from_nlq",
        extra={
            "nlq_preview": nlq[:80],
            "workflow_name_hint": workflow_name,
            "fmt": storage_format,
        },
    )

    try:
        generator = get_generator()
        result = await generator.generate(
            nlq=nlq,
            workflow_name=workflow_name,
            fmt=storage_format,
        )
        # REFRESH CACHE: Ensure the StorageManager picks up the new file
        from rules_engine_mcp.state import get_storage_manager
        get_storage_manager().load()
    except MCPRulesEngineError as exc:
        logger.error(
            "Generation failed: %s",
            exc.message,
            extra={"error_code": exc.code},
        )
        return ToolError(
            session_id=sid,
            error_code=exc.code,
            message=exc.message,
        ).model_dump()
    except Exception:
        logger.exception("Unexpected error in generate_rule_from_nlq")
        return ToolError(
            session_id=sid,
            error_code="MCP_000",
            message="An unexpected error occurred. See server logs for details.",
        ).model_dump()

    # OWASP A3: storage_path is included but is relative/non-sensitive.
    response = GenerationResult(
        session_id=sid,
        workflow_name=result.workflow.workflow_name,
        version=result.workflow.version,
        storage_path=result.storage_path,
        fmt=storage_format,
        retries_used=result.retries_used,
        warnings=result.warnings,
    )

    logger.info(
        "Tool completed: generate_rule_from_nlq",
        extra={
            "workflow_name": result.workflow.workflow_name,
            "retries": result.retries_used,
        },
    )

    return response.model_dump()
