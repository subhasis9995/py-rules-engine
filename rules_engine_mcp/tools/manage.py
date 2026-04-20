"""
MCP Tools: workflow management

Exposes three read/write management tools:
  - ``list_workflows``       — list all workflows in storage.
  - ``get_workflow_schema``  — return the JSON Schema for the Workflow model.
  - ``validate_rule``        — validate a workflow dict against the schema.
  - ``save_rule_to_storage`` — explicitly persist a workflow dict to storage.
"""

from __future__ import annotations

import json

from pydantic import ValidationError

from rules_engine.models.workflow import Workflow
from rules_engine_mcp.exceptions import StorageWriteError
from rules_engine_mcp.logging_utils import get_logger, new_session
from rules_engine_mcp.models import (
    SaveResult,
    SchemaResult,
    ToolError,
    ValidationResult,
    WorkflowListResult,
    WorkflowSummary,
)
from rules_engine_mcp.state import get_storage_manager

logger = get_logger(__name__)


async def list_workflows() -> dict:
    """
    List all workflows currently loaded in the rule engine storage.

    Returns a summary of each workflow's name and available SemVer versions.
    """
    sid = new_session()
    logger.info("Tool invoked: list_workflows")

    try:
        manager = get_storage_manager()
        raw = manager.list_workflows()
    except Exception:
        logger.exception("Failed to list workflows")
        return ToolError(
            session_id=sid, error_code="MCP_000", message="Failed to retrieve workflow list."
        ).model_dump()

    summaries = [WorkflowSummary(name=w["name"], versions=w["versions"]) for w in raw]
    result = WorkflowListResult(session_id=sid, workflows=summaries, total=len(summaries))

    logger.info("Tool completed: list_workflows", extra={"total": len(summaries)})
    return result.model_dump()


async def get_workflow_schema() -> dict:
    """
    Return the JSON Schema that defines the structure of a valid workflow.

    Use this to understand what fields are required when building or
    validating a workflow manually.
    """
    sid = new_session()
    logger.info("Tool invoked: get_workflow_schema")

    schema = Workflow.model_json_schema()
    result = SchemaResult(session_id=sid, schema=schema)

    logger.info("Tool completed: get_workflow_schema")
    return result.model_dump(by_alias=True)


async def validate_rule(rule_json: str) -> dict:
    """
    Validate a workflow JSON string against the PyRulesEngine schema.

    Useful for checking manually written or AI-generated rules before
    saving them to storage.

    Args:
        rule_json: A JSON string containing a workflow object or an array
                   of workflow objects.

    Returns:
        A :class:`ValidationResult` dict with ``is_valid`` flag and any errors.
    """
    sid = new_session()
    logger.info(
        "Tool invoked: validate_rule",
        extra={"input_length": len(rule_json)},
    )

    errors: list[str] = []

    # JSON parse
    try:
        data = json.loads(rule_json)
    except json.JSONDecodeError as exc:
        errors.append(f"Invalid JSON: {exc.msg} at line {exc.lineno}, col {exc.colno}.")
        return ValidationResult(session_id=sid, is_valid=False, errors=errors).model_dump()

    items = data if isinstance(data, list) else [data]

    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            errors.append(f"Item {idx} is not a JSON object.")
            continue
        try:
            Workflow.model_validate(item)
        except ValidationError as exc:
            for e in exc.errors():
                loc = " → ".join(str(p) for p in e["loc"])
                errors.append(f"[workflow[{idx}].{loc}] {e['msg']}")

    is_valid = len(errors) == 0
    result = ValidationResult(session_id=sid, is_valid=is_valid, errors=errors)

    logger.info(
        "Tool completed: validate_rule",
        extra={"is_valid": is_valid, "error_count": len(errors)},
    )
    return result.model_dump()


async def save_rule_to_storage(rule_json: str, storage_format: str = "json") -> dict:
    """
    Validate and explicitly save a workflow JSON string to storage.

    This tool is useful when you have a workflow definition (perhaps from
    ``generate_rule_from_nlq`` or hand-crafted) that you want to persist.

    Args:
        rule_json:      A JSON string containing a single workflow object.
        storage_format: Target file format — ``"json"`` (default) or ``"yaml"``.

    Returns:
        A :class:`SaveResult` dict with the storage path.
    """
    sid = new_session()
    logger.info(
        "Tool invoked: save_rule_to_storage",
        extra={"fmt": storage_format, "input_length": len(rule_json)},
    )

    # 1. Parse + validate
    try:
        data = json.loads(rule_json)
    except json.JSONDecodeError as exc:
        return ToolError(
            session_id=sid,
            error_code="MCP_501",
            message=f"Invalid JSON: {exc.msg}.",
        ).model_dump()

    if isinstance(data, list):
        if not data:
            return ToolError(
                session_id=sid, error_code="MCP_501", message="Workflow array must not be empty."
            ).model_dump()
        data = data[0]  # Save the first workflow when an array is passed.

    try:
        workflow = Workflow.model_validate(data)
    except ValidationError as exc:
        errors = [f"{' → '.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]
        return ToolError(
            session_id=sid,
            error_code="MCP_501",
            message=f"Schema validation failed: {'; '.join(errors[:3])}.",
        ).model_dump()

    # 2. Persist
    manager = get_storage_manager()
    saved_path: str = ""
    for provider in manager._providers:
        if provider.supports_write():
            try:
                saved_path = provider.save(workflow, fmt=storage_format)
                # REFRESH CACHE
                manager.load()
                break
            except Exception as exc:
                raise StorageWriteError(str(exc)) from exc

    if not saved_path:
        return ToolError(
            session_id=sid,
            error_code="MCP_401",
            message="No writable storage provider is registered.",
        ).model_dump()

    result = SaveResult(
        session_id=sid,
        workflow_name=workflow.workflow_name,
        version=workflow.version,
        storage_path=saved_path,
    )

    logger.info(
        "Tool completed: save_rule_to_storage",
        extra={"workflow_name": workflow.workflow_name, "path": saved_path},
    )
    return result.model_dump()
