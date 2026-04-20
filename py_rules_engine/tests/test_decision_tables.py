import pytest

from rules_engine.core.engine import RulesEngine
from rules_engine.models.workflow import (
    DecisionTableDefinition,
    DecisionTableRow,
    HitPolicy,
    Rule,
    RuleExpressionType,
    Workflow,
)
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
async def test_decision_table_first_hit(mock_storage):
    dt_rule = Rule(
        RuleName="DT_First",
        RuleExpressionType=RuleExpressionType.DECISION_TABLE,
        DecisionTable=DecisionTableDefinition(
            HitPolicy=HitPolicy.FIRST,
            Inputs={"age": "customer.age", "country": "customer.country"},
            Rows=[
                DecisionTableRow(
                    conditions={"age": "< 18", "country": "'US'"}, results={"status": "minor_us"}
                ),
                DecisionTableRow(
                    conditions={"age": ">= 18", "country": "in ['US', 'CA']"}, results={"status": "adult_na"}
                ),
                DecisionTableRow(conditions={"age": ""}, results={"status": "default"}),
            ],
        ),
    )
    workflow = Workflow(WorkflowName="TestFlow", Rules=[dt_rule])
    mock_storage.workflows["TestFlow"] = workflow

    engine = RulesEngine(storage_manager=mock_storage)

    results = await engine.execute_all_rules_async("TestFlow", {"customer": {"age": 16, "country": "US"}})
    assert results[0].is_success is True
    assert results[0].action_result.output == {"status": "minor_us"}

    results = await engine.execute_all_rules_async("TestFlow", {"customer": {"age": 20, "country": "CA"}})
    assert results[0].is_success is True
    assert results[0].action_result.output == {"status": "adult_na"}

    results = await engine.execute_all_rules_async("TestFlow", {"customer": {"age": 40, "country": "UK"}})
    assert results[0].is_success is True
    assert results[0].action_result.output == {"status": "default"}


@pytest.mark.asyncio
async def test_decision_table_collect_hit(mock_storage):
    dt_rule = Rule(
        RuleName="DT_Collect",
        RuleExpressionType=RuleExpressionType.DECISION_TABLE,
        DecisionTable=DecisionTableDefinition(
            HitPolicy=HitPolicy.COLLECT,
            Inputs={"score": "score"},
            Rows=[
                DecisionTableRow(conditions={"score": "> 5"}, results={"badge": "beginner"}),
                DecisionTableRow(conditions={"score": "> 10"}, results={"badge": "intermediate"}),
                DecisionTableRow(conditions={"score": "> 20"}, results={"badge": "expert"}),
            ],
        ),
    )
    workflow = Workflow(WorkflowName="TestFlow2", Rules=[dt_rule])
    mock_storage.workflows["TestFlow2"] = workflow

    engine = RulesEngine(storage_manager=mock_storage)

    results = await engine.execute_all_rules_async("TestFlow2", {"score": 15})
    assert results[0].is_success is True
    assert results[0].action_result.output == [{"badge": "beginner"}, {"badge": "intermediate"}]
