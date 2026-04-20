import pytest

from rules_engine.core.engine import RulesEngine
from rules_engine.exceptions import WorkflowNotFoundError


@pytest.mark.asyncio
async def test_engine_execute_all_rules_async(engine: RulesEngine):
    # Relies on TestWorkflow loaded from fixtures
    inputs = {"input1": {"value": 10.0, "active": True, "items": [1, 2, 3]}}

    results = await engine.execute_all_rules_async("TestWorkflow", inputs)

    assert len(results) == 2

    # 1. SimpleRule
    rule1 = results[0]
    assert rule1.rule_name == "SimpleRule"
    assert rule1.is_success is True
    # Action should have returned 10 * 0.1
    assert rule1.action_result is not None
    assert rule1.action_result.output == 1.0

    # 2. BranchRule
    rule2 = results[1]
    assert rule2.rule_name == "BranchRule"
    assert rule2.is_success is True
    assert len(rule2.child_results) == 2


@pytest.mark.asyncio
async def test_engine_short_circuit_and(engine: RulesEngine):
    inputs = {
        "input1": {
            "value": 99,
            "active": False,  # Will fail Child1 in BranchRule
            "items": [1, 2, 3],
        }
    }

    results = await engine.execute_all_rules_async("TestWorkflow", inputs)

    # Simple rule fails
    assert results[0].is_success is False

    # Branch rule fails and short-circuits
    rule2 = results[1]
    assert rule2.is_success is False
    child_results = rule2.child_results
    assert child_results[0].is_success is False
    # Second child was skipped due to AndAlso short circuit
    assert child_results[1].was_skipped is True


@pytest.mark.asyncio
async def test_engine_workflow_not_found(engine: RulesEngine):
    with pytest.raises(WorkflowNotFoundError):
        await engine.execute_all_rules_async("MissingWorkflow", {})
