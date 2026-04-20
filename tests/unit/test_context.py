import pytest

from rules_engine.core.context import ContextManager
from rules_engine.core.evaluator import RuleExpressionEvaluator
from rules_engine.exceptions import CircularParameterReferenceError
from rules_engine.models.workflow import ScopedParam


@pytest.fixture
def context_manager():
    evaluator = RuleExpressionEvaluator()
    return ContextManager(evaluator)


def test_register_safe_inputs(context_manager: ContextManager):
    context_manager.register_inputs({"input1": 10})
    snapshot = context_manager.create_inputs_snapshot()
    assert snapshot == {"input1": 10}


def test_register_unsafe_inputs(context_manager: ContextManager):
    with pytest.raises(ValueError, match="reserved by the engine"):
        context_manager.register_inputs({"len": 10})

    with pytest.raises(ValueError, match="is not a valid identifier"):
        context_manager.register_inputs({"1bad": 10})


def test_global_param_resolution(context_manager: ContextManager):
    context_manager.register_inputs({"base": 10.0})
    params = [
        ScopedParam(Name="tax", Expression="0.2"),
        ScopedParam(Name="total", Expression="base + (base * tax)"),
    ]
    context_manager.resolve_global_params(params)

    global_namespace = context_manager.build_global_namespace()
    assert global_namespace["tax"] == 0.2
    assert global_namespace["total"] == 12.0


def test_local_param_resolution(context_manager: ContextManager):
    context_manager.register_inputs({"base": 10.0})
    context_manager.resolve_global_params([ScopedParam(Name="tax", Expression="0.2")])

    local_params = [
        ScopedParam(Name="discount", Expression="2.0"),
        ScopedParam(Name="final_price", Expression="(base * (1.0 + tax)) - discount"),
    ]
    namespace = context_manager.build_local_namespace(local_params)

    assert namespace["discount"] == 2.0
    assert namespace["final_price"] == 10.0


def test_circular_reference_prevention(context_manager: ContextManager):
    context_manager.register_inputs({})
    params = [
        ScopedParam(Name="loop1", Expression="1"),
        ScopedParam(Name="loop1", Expression="2"),  # redefining same local param Name
    ]
    with pytest.raises(CircularParameterReferenceError):
        context_manager.build_local_namespace(params)
