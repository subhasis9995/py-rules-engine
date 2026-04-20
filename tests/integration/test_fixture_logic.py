import os

import pytest

from rules_engine.core.engine import RulesEngine
from rules_engine.storage.file_system import FileStorageProvider
from rules_engine.storage.manager import StorageManager


@pytest.fixture
def storage_manager():
    # Use the same path as listed in previous turn
    base_path = os.path.join("tests", "fixtures")
    manager = StorageManager()
    provider = FileStorageProvider(base_path)
    manager.register_provider(provider)
    return manager


@pytest.mark.asyncio
async def test_fixture_decision_table(storage_manager):
    """Test Decision Table logic loaded from advanced_routing.json fixture."""
    engine = RulesEngine(storage_manager=storage_manager)

    # Test case 1: Tier 1 approval
    input_data = {"user": {"score": 750, "age": 25}}
    results = await engine.execute_all_rules_async("DecisionModelWorkflow", input_data)
    assert results[0].is_success is True
    assert results[0].action_result.output == {"status": "APPROVED", "tier": 1}

    # Test case 2: Tier 2 approval
    input_data = {"user": {"score": 650, "age": 22}}
    results = await engine.execute_all_rules_async("DecisionModelWorkflow", input_data)
    assert results[0].is_success is True
    assert results[0].action_result.output == {"status": "APPROVED", "tier": 2}

    # Test case 3: Declined
    input_data = {"user": {"score": 500, "age": 25}}
    results = await engine.execute_all_rules_async("DecisionModelWorkflow", input_data)
    assert results[0].is_success is True
    assert results[0].action_result.output == {"status": "DECLINED", "tier": 0}


@pytest.mark.asyncio
async def test_fixture_switch_routing(storage_manager):
    """Test Switch routing logic loaded from advanced_routing.json fixture."""
    engine = RulesEngine(storage_manager=storage_manager)

    # Test admin path
    admin_input = {"user": {"role": "admin"}}
    results = await engine.execute_all_rules_async("SwitchRoutingWorkflow", admin_input)
    assert results[0].is_success is True
    # The output from child rule "AdminPath" action
    assert results[0].child_results[0].action_result.output == {"access": "full"}

    # Test default path
    guest_input = {"user": {"role": "guest"}}
    results = await engine.execute_all_rules_async("SwitchRoutingWorkflow", guest_input)
    assert results[0].is_success is True
    assert results[0].child_results[0].action_result.output == {"access": "none"}
