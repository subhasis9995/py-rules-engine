from pathlib import Path

import pytest

from rules_engine.core.engine import RulesEngine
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
async def test_hierarchical_jdm_success(rules_engine):
    # input_data.amount = 60
    # level1_value = 60 -> > 0 (Success)
    # level2 base_input = 60 * 2 = 120
    # level3 FinalCheck = 120 > 100 (Success)
    inputs = {"input_data": {"amount": 60}}

    results = await rules_engine.execute_all_rules_async("HierarchicalJDM", inputs)
    assert len(results) == 1
    r1 = results[0]
    assert r1.rule_name == "CallLevel2"
    assert r1.is_success is True

    # Assert Level 2 result from action output
    level2_results = r1.action_result.output
    assert isinstance(level2_results, list)
    assert len(level2_results) == 1

    l2_rule = level2_results[0]
    assert l2_rule["RuleName"] == "CallLevel3"
    assert l2_rule["IsSuccess"] is True

    # Assert Level 3 result from Level 2 action output
    level3_results = l2_rule["ActionResult"]["Output"]
    assert isinstance(level3_results, list)
    assert len(level3_results) == 1

    l3_rule = level3_results[0]
    assert l3_rule["RuleName"] == "FinalCheck"
    assert l3_rule["IsSuccess"] is True


@pytest.mark.asyncio
async def test_hierarchical_jdm_failure(rules_engine):
    # input_data.amount = 40
    # level1_value = 40 -> > 0 (Success)
    # level2 base_input = 40 * 2 = 80
    # level3 FinalCheck = 80 > 100 (Failure)
    inputs = {"input_data": {"amount": 40}}

    results = await rules_engine.execute_all_rules_async("HierarchicalJDM", inputs)
    assert len(results) == 1
    r1 = results[0]
    assert r1.is_success is True

    level2_results = r1.action_result.output
    l2_rule = level2_results[0]
    assert l2_rule["IsSuccess"] is True

    level3_results = l2_rule["ActionResult"]["Output"]
    l3_rule = level3_results[0]
    assert l3_rule["RuleName"] == "FinalCheck"
    assert l3_rule["IsSuccess"] is False
