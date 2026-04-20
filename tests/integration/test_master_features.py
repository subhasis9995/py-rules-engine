import os

import pytest

from rules_engine.core.engine import RulesEngine
from rules_engine.storage.file_system import FileStorageProvider
from rules_engine.storage.manager import StorageManager


@pytest.fixture
def master_storage():
    base_path = os.path.join("tests", "fixtures")
    manager = StorageManager()
    provider = FileStorageProvider(base_path)
    manager.register_provider(provider)
    return manager


@pytest.fixture
def master_input():
    """Complete input set for MasterFeaturesDemo to avoid undefined variable warnings."""
    return {
        "user": {"type": "GOLD"},
        "order": {"total": 500, "items_count": 5},
        "request": {"channel": "WEB", "geo": "US"},
        "items": [
            {"title": "Cheap Item", "price": 5},
            {"title": "Expensive Item", "price": 50},
            {"title": "Another Expensive", "price": 100},
        ],
    }


@pytest.mark.asyncio
async def test_master_xor_logic(master_storage, master_input):
    engine = RulesEngine(storage_manager=master_storage)

    # Gold Case (XOR success)
    res = await engine.execute_all_rules_async("MasterFeaturesDemo", master_input)
    rule_res = next(r for r in res if r.rule_name == "Feature1_Logical_Xor")
    assert rule_res.is_success is True
    assert rule_res.action_result.output == "Targeted status achieved"

    # Bronze Case (XOR failure)
    master_input["user"]["type"] = "BRONZE"
    res_fail = await engine.execute_all_rules_async("MasterFeaturesDemo", master_input)
    rule_res_fail = next(r for r in res_fail if r.rule_name == "Feature1_Logical_Xor")
    assert rule_res_fail.is_success is False


@pytest.mark.asyncio
async def test_master_decision_table_collect(master_storage, master_input):
    engine = RulesEngine(storage_manager=master_storage)

    res = await engine.execute_all_rules_async("MasterFeaturesDemo", master_input)
    rule_res = next(r for r in res if r.rule_name == "Feature2_DecisionTable_Collect")

    assert rule_res.is_success is True
    # Should collect FREE_SHIPPING and GOLD_BADGE because total is 500
    output = rule_res.action_result.output
    assert "FREE_SHIPPING" in str(output)
    assert "GOLD_BADGE" in str(output)


@pytest.mark.asyncio
async def test_master_switch_nested_dt(master_storage, master_input):
    engine = RulesEngine(storage_manager=master_storage)

    res = await engine.execute_all_rules_async("MasterFeaturesDemo", master_input)
    rule_res = next(r for r in res if r.rule_name == "Feature3_Switch_Routing")

    assert rule_res.is_success is True
    # Match WebSpecificLogic
    web_logic_result = next(r for r in rule_res.child_results if r.rule_name == "WebSpecificLogic")
    assert web_logic_result.is_success is True
    assert web_logic_result.action_result.output == {"tax_multiplier": 1.2}


@pytest.mark.asyncio
async def test_master_jmespath_transformation(master_storage, master_input):
    engine = RulesEngine(storage_manager=master_storage)

    res = await engine.execute_all_rules_async("MasterFeaturesDemo", master_input)
    rule_res = next(r for r in res if r.rule_name == "Feature4_DataTransformation")

    assert rule_res.is_success is True
    output = rule_res.action_result.output
    assert len(output) == 2
    assert output[0]["name"] == "Expensive Item"


@pytest.mark.asyncio
async def test_master_workflow_chaining(master_storage, master_input):
    engine = RulesEngine(storage_manager=master_storage)

    res = await engine.execute_all_rules_async("MasterFeaturesDemo", master_input)
    rule_res = next(r for r in res if r.rule_name == "Feature5_Chaining_External")

    assert rule_res.is_success is True
    # HelperWorkflow takes val=500, doubles it, returns 1000
    chained_results = rule_res.action_result.output
    assert chained_results[0]["RuleName"] == "HelperDouble"
    assert chained_results[0]["ActionResult"]["Output"] == 1000
