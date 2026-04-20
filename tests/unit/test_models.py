import pytest
from pydantic import ValidationError

from rules_engine.models.workflow import Rule, ScopedParam, Workflow


def test_workflow_valid_semver():
    wf = Workflow(WorkflowName="Test", Version="2.1.0", Rules=[Rule(RuleName="R1", Expression="true")])
    assert wf.version == "2.1.0"


def test_workflow_invalid_semver():
    with pytest.raises(ValidationError, match="is not valid SemVer"):
        Workflow(WorkflowName="Test", Version="v1", Rules=[Rule(RuleName="R1", Expression="true")])


def test_rule_validation():
    # Valid leaf
    leaf = Rule(RuleName="Leaf", Expression="true")
    assert leaf.expression == "true"

    # Valid branch
    branch = Rule(RuleName="Branch", Operator="AndAlso", Rules=[leaf])
    assert len(branch.rules) == 1

    # Invalid (both expression and rules)
    with pytest.raises(ValidationError, match="structure is invalid"):
        Rule(RuleName="Bad", Expression="true", Operator="And", Rules=[leaf])

    # Invalid (neither expression nor rules)
    with pytest.raises(ValidationError, match="structure is invalid"):
        Rule(RuleName="BadNode")


def test_scoped_param_validation():
    valid = ScopedParam(Name="var_1", Expression="1")
    assert valid.name == "var_1"

    with pytest.raises(ValidationError, match="is not a valid identifier"):
        ScopedParam(Name="1invalid", Expression="1")
