import pytest
import json
import yaml
from pathlib import Path
from typing import Dict, Any

from rules_engine.core.engine import RulesEngine
from rules_engine.storage.manager import StorageManager
from rules_engine.storage.file_system import FileStorageProvider

import os

@pytest.fixture
def manager() -> StorageManager:
    """Setup a rules engine manager pointing to the fixtures directory."""
    mgr = StorageManager()
    
    base_path = os.path.join("tests", "fixtures")
    mgr.register_provider(FileStorageProvider(base_path))
    mgr.load()
    return mgr

@pytest.fixture
def engine(manager: StorageManager) -> RulesEngine:
    return RulesEngine(manager)

@pytest.mark.asyncio
async def test_fraud_detection_high_velocity(engine: RulesEngine):
    # Triggers because new device + high velocity > 5
    inputs = {
        "transaction": {"amount": 2000, "dest_country": "UK"},
        "security": {"is_recognized_device": False, "transfers_last_hour": 7}
    }
    results = await engine.execute_all_rules_async("FraudDetectionPipeline", inputs)
    assert len(results) == 1
    assert results[0].is_success is True
    assert results[0].success_event == "FraudDetected_BlockTransfer"

@pytest.mark.asyncio
async def test_fraud_detection_sanctioned_country(engine: RulesEngine):
    # Triggers because dest country is sanctioned, even if low amount inside recognized device
    inputs = {
        "transaction": {"amount": 5, "dest_country": "Syria"},
        "security": {"is_recognized_device": True, "transfers_last_hour": 1}
    }
    results = await engine.execute_all_rules_async("FraudDetectionPipeline", inputs)
    assert len(results) == 1
    assert results[0].is_success is True
    assert results[0].success_event == "FraudDetected_BlockTransfer"

@pytest.mark.asyncio
async def test_healthcare_claim_denied_limit(engine: RulesEngine):
    inputs = {
        "patient":   { "policy_status": "Active" },
        "claim":     { "icd_10_code": "E11.9", "billing_amount": 1500 },
        "policy":  { "annual_limit": 50000, "used_limit": 49000 }
    }
    results = await engine.execute_all_rules_async("AutoAdjudicateClaim", inputs)
    assert results[0].is_success is False
    assert results[0].rule.error_message == "Claim denied due to policy violations."

@pytest.mark.asyncio
async def test_healthcare_claim_approved(engine: RulesEngine):
    inputs = {
        "patient": { "policy_status": "Active" },
        "claim":   { "icd_10_code": "I10", "billing_amount": 500 },
        "policy":  { "annual_limit": 50000, "used_limit": 4000 }
    }
    results = await engine.execute_all_rules_async("AutoAdjudicateClaim", inputs)
    assert results[0].is_success is True
    assert results[0].success_event == "ClaimApproved"

@pytest.mark.asyncio
async def test_cybersecurity_unmanaged_device_blocked(engine: RulesEngine):
    inputs = {
        "device": { "is_mdm_enrolled": False },
        "user": { "groups": ["senior_eng"] }
    }
    results = await engine.execute_all_rules_async("S3ProductionMountAcl", inputs)
    
    assert results[0].is_success is False
    assert results[0].rule_name == "MustHaveManagedDevice"
    assert results[0].rule.error_message == "Access Denied: Device not managed by IT."

@pytest.mark.asyncio
async def test_cybersecurity_authorized(engine: RulesEngine):
    inputs = {
        "device": { "is_mdm_enrolled": True },
        "user": { "groups": ["frontend_dev", "senior_eng"] }
    }
    results = await engine.execute_all_rules_async("S3ProductionMountAcl", inputs)
    
    assert results[0].is_success is True
    assert results[0].rule_name == "MustHaveManagedDevice"
    
    # Second rule requires engineering group
    assert results[1].is_success is True
    assert results[1].rule_name == "RequireEngineeringOrDevOps"
    assert results[1].success_event == "Authorized"
