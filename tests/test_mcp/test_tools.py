"""
Tests for MCP tool handlers.

Each test patches the server singletons (get_generator, get_storage_manager,
get_engine) to avoid full server startup.  No LLM API calls are made.
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from rules_engine_mcp.logging_utils import new_session

# A minimal valid workflow JSON for reuse across tests.
_VALID_WORKFLOW_JSON = json.dumps(
    [
        {
            "WorkflowName": "OrderApproval",
            "Version": "1.0.0",
            "Rules": [
                {
                    "RuleName": "CheckAmount",
                    "RuleExpressionType": "LambdaExpression",
                    "Expression": "input1.amount > 100",
                    "ErrorMessage": "Amount too low",
                    "ErrorType": "Error",
                }
            ],
        }
    ]
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_storage_manager(writable: bool = True) -> MagicMock:
    manager = MagicMock()
    manager.list_workflows.return_value = [
        {"name": "OrderApproval", "versions": ["1.0.0"]},
        {"name": "DiscountWorkflow", "versions": ["1.0.0", "1.1.0"]},
    ]

    provider = MagicMock()
    provider.supports_write.return_value = writable
    provider.save.return_value = "/rules/OrderApproval_1.0.0.json"
    provider.provider_name = "MockProvider"
    manager._providers = [provider]

    return manager


# ---------------------------------------------------------------------------
# manage.list_workflows
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_workflows_returns_all():
    new_session()
    manager = _make_storage_manager()

    with patch("rules_engine_mcp.tools.manage.get_storage_manager", return_value=manager):
        from rules_engine_mcp.tools.manage import list_workflows

        result = await list_workflows()

    assert result["total"] == 2
    names = [w["name"] for w in result["workflows"]]
    assert "OrderApproval" in names
    assert "DiscountWorkflow" in names


# ---------------------------------------------------------------------------
# manage.get_workflow_schema
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_workflow_schema_returns_dict():
    new_session()
    from rules_engine_mcp.tools.manage import get_workflow_schema

    result = await get_workflow_schema()

    assert "schema" in result
    assert isinstance(result["schema"], dict)
    # The Workflow schema should reference WorkflowName.
    assert "WorkflowName" in str(result["schema"])


# ---------------------------------------------------------------------------
# manage.validate_rule
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_validate_rule_valid_workflow():
    new_session()
    from rules_engine_mcp.tools.manage import validate_rule

    result = await validate_rule(_VALID_WORKFLOW_JSON)

    assert result["is_valid"] is True
    assert result["errors"] == []


@pytest.mark.asyncio
async def test_validate_rule_invalid_json():
    new_session()
    from rules_engine_mcp.tools.manage import validate_rule

    result = await validate_rule("{bad json}")

    assert result["is_valid"] is False
    assert any("Invalid JSON" in e for e in result["errors"])


@pytest.mark.asyncio
async def test_validate_rule_missing_required_field():
    new_session()
    from rules_engine_mcp.tools.manage import validate_rule

    bad = json.dumps([{"Version": "1.0.0", "Rules": []}])
    result = await validate_rule(bad)

    assert result["is_valid"] is False
    assert len(result["errors"]) > 0


# ---------------------------------------------------------------------------
# manage.save_rule_to_storage
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_save_rule_to_storage_success():
    new_session()
    manager = _make_storage_manager(writable=True)

    with patch("rules_engine_mcp.tools.manage.get_storage_manager", return_value=manager):
        from rules_engine_mcp.tools.manage import save_rule_to_storage

        result = await save_rule_to_storage(_VALID_WORKFLOW_JSON, "json")

    assert "error_code" not in result
    assert result["workflow_name"] == "OrderApproval"
    assert result["storage_path"] == "/rules/OrderApproval_1.0.0.json"


@pytest.mark.asyncio
async def test_save_rule_to_storage_invalid_json_returns_error():
    new_session()
    manager = _make_storage_manager()

    with patch("rules_engine_mcp.tools.manage.get_storage_manager", return_value=manager):
        from rules_engine_mcp.tools.manage import save_rule_to_storage

        result = await save_rule_to_storage("{bad json}")

    assert "error_code" in result


# ---------------------------------------------------------------------------
# tools.generate.generate_rule_from_nlq
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_generate_rule_from_nlq_success():
    new_session()
    from rules_engine.models.workflow import Workflow
    from rules_engine_mcp.nlq.generator import GenerationResult

    mock_workflow = Workflow.model_validate(json.loads(_VALID_WORKFLOW_JSON)[0])
    mock_result = GenerationResult(
        workflow=mock_workflow,
        storage_path="/rules/OrderApproval_1.0.0.json",
        retries_used=0,
    )

    mock_generator = AsyncMock()
    mock_generator.generate.return_value = mock_result

    with patch("rules_engine_mcp.tools.generate.get_generator", return_value=mock_generator):
        from rules_engine_mcp.tools.generate import generate_rule_from_nlq

        result = await generate_rule_from_nlq("Approve orders above 100")

    assert "error_code" not in result
    assert result["workflow_name"] == "OrderApproval"
    assert result["retries_used"] == 0


@pytest.mark.asyncio
async def test_generate_rule_from_nlq_returns_error_on_failure():
    new_session()
    from rules_engine_mcp.exceptions import NLQInputError

    mock_generator = AsyncMock()
    mock_generator.generate.side_effect = NLQInputError("NLQ input must not be empty.")

    with patch("rules_engine_mcp.tools.generate.get_generator", return_value=mock_generator):
        from rules_engine_mcp.tools.generate import generate_rule_from_nlq

        result = await generate_rule_from_nlq("")

    assert "error_code" in result
    assert result["error_code"] == "MCP_101"


# ---------------------------------------------------------------------------
# tools.execute
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_execute_workflow_success():
    new_session()
    import rules_engine_mcp.server as mcp_server
    from rules_engine.models.workflow import Workflow

    # Mock RuleResult
    mock_result = MagicMock()
    mock_result.rule_name = "CheckAmount"
    mock_result.is_success = True
    mock_result.was_skipped = False
    mock_result.success_event = "APPROVED"
    mock_result.exception_message = None
    mock_result.duration_ms = 1.5
    mock_result.action_result = None
    mock_result.child_results = []

    mock_engine = AsyncMock()
    mock_engine.execute_all_rules_async.return_value = [mock_result]

    mock_workflow = Workflow.model_validate(json.loads(_VALID_WORKFLOW_JSON)[0])
    mock_manager = MagicMock()
    mock_manager.get_workflow.return_value = mock_workflow

    # Patch the server-level singletons directly.
    mcp_server._engine = mock_engine
    mcp_server._storage_manager = mock_manager
    try:
        from rules_engine_mcp.tools.execute import execute_workflow

        result = await execute_workflow("OrderApproval", {"input1": {"amount": 150}})
    finally:
        mcp_server._engine = None
        mcp_server._storage_manager = None

    assert "error_code" not in result
    assert result["workflow_name"] == "OrderApproval"
    assert result["total_rules_evaluated"] == 1
    assert result["results"][0]["is_success"] is True


@pytest.mark.asyncio
async def test_execute_workflow_not_found_returns_error():
    new_session()
    import rules_engine_mcp.server as mcp_server
    from rules_engine.exceptions import WorkflowNotFoundError

    mock_engine = AsyncMock()
    mock_engine.execute_all_rules_async.side_effect = WorkflowNotFoundError("MissingWorkflow")

    mock_manager = MagicMock()

    mcp_server._engine = mock_engine
    mcp_server._storage_manager = mock_manager
    try:
        from rules_engine_mcp.tools.execute import execute_workflow

        result = await execute_workflow("MissingWorkflow", {})
    finally:
        mcp_server._engine = None
        mcp_server._storage_manager = None

    assert result["error_code"] == "RE_101"


# ---------------------------------------------------------------------------
# tools.explain
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_explain_rule_success():
    new_session()
    import rules_engine_mcp.server as mcp_server
    from rules_engine.models.workflow import Workflow

    mock_workflow = Workflow.model_validate(json.loads(_VALID_WORKFLOW_JSON)[0])
    mock_manager = MagicMock()
    mock_manager.get_workflow.return_value = mock_workflow

    mock_backend = AsyncMock()
    mock_backend.backend_name = "mock"
    mock_backend.model_name = "mock-model"
    mock_backend.generate.return_value = "This workflow approves orders above 100."

    mcp_server._storage_manager = mock_manager
    mcp_server._backend = mock_backend
    try:
        from rules_engine_mcp.tools.explain import explain_rule

        result = await explain_rule("OrderApproval")
    finally:
        mcp_server._storage_manager = None
        mcp_server._backend = None

    assert "error_code" not in result
    assert "approves orders" in result["explanation"]


@pytest.mark.asyncio
async def test_explain_rule_workflow_not_found():
    new_session()
    import rules_engine_mcp.server as mcp_server

    mock_manager = MagicMock()
    mock_manager.get_workflow.return_value = None  # not found

    mock_backend = AsyncMock()

    mcp_server._storage_manager = mock_manager
    mcp_server._backend = mock_backend
    try:
        from rules_engine_mcp.tools.explain import explain_rule

        result = await explain_rule("NonExistent")
    finally:
        mcp_server._storage_manager = None
        mcp_server._backend = None

    assert result["error_code"] == "RE_101"
