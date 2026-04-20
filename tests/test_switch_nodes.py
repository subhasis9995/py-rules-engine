import pytest

from rules_engine.core.engine import RulesEngine
from rules_engine.models.workflow import Rule, RuleExpressionType, Workflow
from rules_engine.storage.manager import StorageManager


@pytest.fixture
def mock_storage():
    class MockStorage(StorageManager):
        def __init__(self):
            self.workflows = {}

        def list_workflows(self):
            return []

        def get_workflow(self, name, version=None):
            return self.workflows.get(name)

        def health_check(self):
            return {"mock": True}

        def load(self):
            pass

        async def reload_async(self):
            return 0

    return MockStorage()


@pytest.mark.asyncio
async def test_switch_node_branching(mock_storage):
    switch_rule = Rule(
        RuleName="SwitchTest",
        RuleExpressionType=RuleExpressionType.SWITCH,
        Expression="customer_type",
        SwitchBranches={
            "VIP": [Rule(RuleName="VIP_Rule", Expression="amount > 100")],
            "Standard": [Rule(RuleName="Standard_Rule", Expression="amount > 500")],
            "default": [Rule(RuleName="Default_Rule", Expression="amount > 1000")],
        },
    )

    workflow = Workflow(WorkflowName="SwitchFlow", Rules=[switch_rule])
    mock_storage.workflows["SwitchFlow"] = workflow
    engine = RulesEngine(storage_manager=mock_storage)

    # VIP path
    res_vip = await engine.execute_all_rules_async("SwitchFlow", {"customer_type": "VIP", "amount": 150})
    assert res_vip[0].is_success is True
    assert len(res_vip[0].child_results) == 1
    assert res_vip[0].child_results[0].rule.rule_name == "VIP_Rule"
    assert res_vip[0].child_results[0].is_success is True

    # Standard path failing
    res_std = await engine.execute_all_rules_async("SwitchFlow", {"customer_type": "Standard", "amount": 150})
    assert res_std[0].is_success is False
    assert res_std[0].child_results[0].rule.rule_name == "Standard_Rule"

    # Default path
    res_def = await engine.execute_all_rules_async("SwitchFlow", {"customer_type": "Unknown", "amount": 2000})
    assert res_def[0].is_success is True
    assert res_def[0].child_results[0].rule.rule_name == "Default_Rule"
