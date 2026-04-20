from pathlib import Path

import pytest

from rules_engine.core.engine import RulesEngine
from rules_engine.core.evaluator import RuleExpressionEvaluator
from rules_engine.storage.file_system import FileStorageProvider
from rules_engine.storage.manager import StorageManager


@pytest.fixture
def fixtures_dir() -> Path:
    return Path(__file__).parent / "fixtures"


@pytest.fixture
def storage_manager(fixtures_dir: Path) -> StorageManager:
    manager = StorageManager()
    manager.register_provider(FileStorageProvider(fixtures_dir, recursive=False))
    return manager


@pytest.fixture
def evaluator() -> RuleExpressionEvaluator:
    return RuleExpressionEvaluator()


@pytest.fixture
def engine(storage_manager: StorageManager, evaluator: RuleExpressionEvaluator) -> RulesEngine:
    return RulesEngine(storage_manager=storage_manager, evaluator=evaluator)
