from pathlib import Path

import pytest

from rules_engine.core.engine import RulesEngine
from rules_engine.models.workflow import Rule, RuleExpressionType, RuleOperator, Workflow
from rules_engine.storage.file_system import FileStorageProvider
from rules_engine.storage.manager import StorageManager


@pytest.fixture
def rules_engine():
    fixtures_dir = Path(__file__).parent.parent / "fixtures"
    provider = FileStorageProvider(fixtures_dir)
    manager = StorageManager()
    manager.register_provider(provider)
    return RulesEngine(storage_manager=manager)


@pytest.mark.asyncio
async def test_missing_input_graceful_failure(rules_engine):
    inputs = {}  # Missing user.profile entirely
    results = await rules_engine.execute_all_rules_async("MissingInputWF", inputs)
    assert len(results) == 1
    r = results[0]
    assert r.is_success is False
    assert r.exception_message is not None


@pytest.mark.asyncio
async def test_partial_tree_failure_or(rules_engine):
    inputs = {"input_val": 1}
    # missing.property will fail, but input_val == 1 will succeed. Thus OR should succeed.
    results = await rules_engine.execute_all_rules_async("PartialFailureWF", inputs)
    assert len(results) == 1
    r = results[0]
    assert r.is_success is True
    assert len(r.child_results) == 2
    assert r.child_results[0].is_success is False
    assert r.child_results[0].exception_message is not None
    assert r.child_results[1].is_success is True


@pytest.mark.asyncio
async def test_switch_mismatch(rules_engine):
    inputs = {"status": "UNKNOWN"}
    results = await rules_engine.execute_all_rules_async("SwitchMismatchWF", inputs)
    assert len(results) == 1
    r = results[0]
    assert r.is_success is False
    assert "No matching branch" in (r.exception_message or "")


@pytest.mark.asyncio
async def test_infinite_loop_protection(rules_engine):
    inputs = {}
    results = await rules_engine.execute_all_rules_async("InfiniteLoopA", inputs)
    assert len(results) == 1
    r = results[0]

    def find_value_error(res):
        if res.action_result and res.action_result.exception == "ValueError":
            return True
        if res.action_result and isinstance(res.action_result.output, list):
            for child in res.action_result.output:
                if isinstance(child, dict):
                    # Check the serialized ActionResult in the child
                    ar = child.get("ActionResult")
                    if ar and ar.get("Exception") == "ValueError":
                        return True
                    if ar and ar.get("Output") and isinstance(ar.get("Output"), list):
                        # Recursive search in standard nested list format
                        class FakeResult:
                            pass

                        for c in ar["Output"]:
                            fr = FakeResult()
                            from rules_engine.models.results import ActionResult

                            fr.action_result = ActionResult(
                                exception=c.get("ActionResult", {}).get("Exception"),
                                output=c.get("ActionResult", {}).get("Output"),
                            )
                            if find_value_error(fr):
                                return True
        return False

    assert find_value_error(r)


@pytest.mark.asyncio
async def test_nesting_depth_violation():
    # Build a deep tree programmatically for an 15 levels depth where 10 is the default limit.
    def build_deep_rule(depth: int) -> list[Rule]:
        if depth == 0:
            return [
                Rule(
                    RuleName="Leaf",
                    RuleExpressionType=RuleExpressionType.LAMBDA_EXPRESSION,
                    Expression="true",
                )
            ]
        return [
            Rule(
                RuleName=f"Node{depth}",
                RuleExpressionType=RuleExpressionType.LAMBDA_EXPRESSION,
                Operator=RuleOperator.AND,
                Rules=build_deep_rule(depth - 1),
            )
        ]

    workflow = Workflow(WorkflowName="DeepWF", Version="1.0.0", Rules=build_deep_rule(15))

    manager = StorageManager()
    # Mocking internal state to avoid file writing
    manager._index["DeepWF"] = {"1.0.0": workflow}
    manager._loaded = True

    engine = RulesEngine(storage_manager=manager)
    results = await engine.execute_all_rules_async("DeepWF", {})
    assert len(results) == 1
    root_result = results[0]

    def find_depth_fail(res):
        if res.exception_message and "Max rule nesting depth" in res.exception_message:
            return True
        for c in res.child_results:
            if find_depth_fail(c):
                return True
        return False

    assert find_depth_fail(root_result)
