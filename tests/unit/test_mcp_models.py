import pytest
from pydantic import ValidationError

from rules_engine_mcp.models import (
    GenerationResult,
    ValidationResult,
    WorkflowSummary,
    WorkflowListResult,
    SchemaResult,
    SaveResult,
    RuleExecutionDetail,
    ExecutionResult,
    ExplainResult,
    ToolError
)

def test_generation_result_model():
    res = GenerationResult(
        session_id="s123",
        workflow_name="MyWF",
        version="1.0.0",
        storage_path="path/to/wf",
        fmt="json",
        retries_used=1,
        warnings=["minor issue"]
    )
    assert res.session_id == "s123"
    assert res.workflow_name == "MyWF"

def test_validation_result_model():
    res = ValidationResult(session_id="s123", is_valid=False, errors=["Schema missing"])
    assert res.is_valid is False
    assert len(res.errors) == 1

def test_workflow_summary_model():
    res = WorkflowSummary(name="Promo", versions=["1.0.0"])
    assert res.name == "Promo"
    assert "1.0.0" in res.versions

def test_workflow_list_result_model():
    summary = WorkflowSummary(name="Promo", versions=["1.0.0"])
    res = WorkflowListResult(session_id="s123", workflows=[summary], total=1)
    assert res.total == 1
    assert len(res.workflows) == 1

def test_schema_result_model():
    res = SchemaResult(session_id="s123", schema={"type": "object"})
    # Pydantic populates schema_ due to alias override, accessing it
    assert res.schema_["type"] == "object"

def test_save_result_model():
    res = SaveResult(session_id="s123", workflow_name="WF", version="1.0.0", storage_path="/path")
    assert res.storage_path == "/path"

def test_execution_result_model():
    detail = RuleExecutionDetail(
        rule_name="LeafA", is_success=True, was_skipped=False, duration_ms=1.5
    )
    res = ExecutionResult(
        session_id="s1",
        workflow_name="WF",
        version_used="1.0.0",
        results=[detail],
        total_rules_evaluated=1,
        total_duration_ms=1.5
    )
    assert res.total_rules_evaluated == 1
    assert res.results[0].rule_name == "LeafA"

def test_explain_result_model():
    res = ExplainResult(session_id="s1", workflow_name="WF", version="1.0.0", explanation="This is an explanation.")
    assert res.explanation == "This is an explanation."

def test_tool_error_model():
    res = ToolError(session_id="s1", error_code="E001", message="Execution failed")
    assert res.error_code == "E001"
