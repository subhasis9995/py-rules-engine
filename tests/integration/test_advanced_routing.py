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
def memory_storage():
    class MemoryStorage(StorageManager):
        def __init__(self):
            self.workflows = {}

        def list_workflows(self):
            return []

        def get_workflow(self, name, version=None):
            return self.workflows.get(name)

        def health_check(self):
            return {"status": "ok"}

        def load(self):
            pass

        async def reload_async(self):
            return 0

    return MemoryStorage()


@pytest.mark.asyncio
async def test_risk_assessment_decision_table(memory_storage):
    """Test a proprietary credit risk assessment table ensuring robust execution routing."""
    risk_rule = Rule(
        RuleName="CreditRiskTable",
        RuleExpressionType=RuleExpressionType.DECISION_TABLE,
        DecisionTable=DecisionTableDefinition(
            HitPolicy=HitPolicy.FIRST,
            Inputs={"credit_score": "applicant.score"},
            Rows=[
                DecisionTableRow(
                    conditions={"credit_score": ">= 750"}, results={"risk_level": "LOW", "approved": True}
                ),
                DecisionTableRow(
                    conditions={"credit_score": ">= 600"}, results={"risk_level": "MEDIUM", "approved": True}
                ),
                DecisionTableRow(
                    conditions={"credit_score": "< 600"}, results={"risk_level": "HIGH", "approved": False}
                ),
                DecisionTableRow(
                    conditions={"credit_score": ""}, results={"risk_level": "UNKNOWN", "approved": False}
                ),
            ],
        ),
    )
    workflow = Workflow(WorkflowName="RiskAssessmentWorkflow", Rules=[risk_rule])
    memory_storage.workflows["RiskAssessmentWorkflow"] = workflow

    engine = RulesEngine(storage_manager=memory_storage)

    # Excellent score
    res_high = await engine.execute_all_rules_async("RiskAssessmentWorkflow", {"applicant": {"score": 800}})
    assert res_high[0].is_success is True
    assert res_high[0].action_result.output == {"risk_level": "LOW", "approved": True}

    # Poor score
    res_poor = await engine.execute_all_rules_async("RiskAssessmentWorkflow", {"applicant": {"score": 550}})
    assert res_poor[0].is_success is True
    assert res_poor[0].action_result.output == {"risk_level": "HIGH", "approved": False}


@pytest.mark.asyncio
async def test_user_role_switch_routing(memory_storage):
    """Test a proprietary user role router leveraging the new switch node capabilities."""
    role_router_rule = Rule(
        RuleName="RoleRouter",
        RuleExpressionType=RuleExpressionType.SWITCH,
        Expression="user.role",
        SwitchBranches={
            "admin": [
                Rule(
                    RuleName="AdminAccess",
                    Expression="true",
                    Actions={
                        "OnSuccess": {
                            "Name": "OutputExpression",
                            "Context": {"Expression": "{'access_granted': True, 'level': 'full'}"},
                        }
                    },
                )
            ],
            "editor": [
                Rule(
                    RuleName="EditorAccess",
                    Expression="true",
                    Actions={
                        "OnSuccess": {
                            "Name": "OutputExpression",
                            "Context": {"Expression": "{'access_granted': True, 'level': 'write'}"},
                        }
                    },
                )
            ],
            "default": [
                Rule(
                    RuleName="ViewerAccess",
                    Expression="true",
                    Actions={
                        "OnSuccess": {
                            "Name": "OutputExpression",
                            "Context": {"Expression": "{'access_granted': True, 'level': 'read_only'}"},
                        }
                    },
                )
            ],
        },
    )

    workflow = Workflow(WorkflowName="AccessControlWorkflow", Rules=[role_router_rule])
    memory_storage.workflows["AccessControlWorkflow"] = workflow
    engine = RulesEngine(storage_manager=memory_storage)

    # Admin path
    res_admin = await engine.execute_all_rules_async("AccessControlWorkflow", {"user": {"role": "admin"}})
    assert res_admin[0].is_success is True
    assert res_admin[0].child_results[0].rule.rule_name == "AdminAccess"

    # Editor path
    res_editor = await engine.execute_all_rules_async("AccessControlWorkflow", {"user": {"role": "editor"}})
    assert res_editor[0].is_success is True
    assert res_editor[0].child_results[0].rule.rule_name == "EditorAccess"

    # Default viewer path
    res_viewer = await engine.execute_all_rules_async("AccessControlWorkflow", {"user": {"role": "guest"}})
    assert res_viewer[0].is_success is True
    assert res_viewer[0].child_results[0].rule.rule_name == "ViewerAccess"
