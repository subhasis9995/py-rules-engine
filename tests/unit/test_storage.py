import pytest

from rules_engine.exceptions import StorageProviderError, WorkflowNotFoundError
from rules_engine.storage.file_system import FileStorageProvider
from rules_engine.storage.manager import StorageManager


def test_file_storage_provider(fixtures_dir):
    provider = FileStorageProvider(fixtures_dir, recursive=False)
    workflows = provider.load_all()
    assert len(workflows) > 0
    names = [w.workflow_name for w in workflows]
    assert "TestWorkflow" in names


def test_file_storage_provider_path_traversal(fixtures_dir):
    provider = FileStorageProvider(fixtures_dir, recursive=False)
    # Manually force path traversal on a private method as if attacker gave a bad path
    with pytest.raises(StorageProviderError, match="outside the rules directory"):
        provider._assert_safe_path(fixtures_dir / "../../etc/passwd")


def test_storage_manager(fixtures_dir):
    manager = StorageManager()
    manager.register_provider(FileStorageProvider(fixtures_dir, recursive=False))

    # Implicit load on first access
    wf = manager.get_workflow("TestWorkflow")
    assert wf is not None
    assert wf.version == "1.0.0"

    # Strict access
    wf_strict = manager.get_workflow_strict("TestWorkflow", "1.0.0")
    assert wf_strict.version == "1.0.0"

    with pytest.raises(WorkflowNotFoundError):
        manager.get_workflow_strict("NonExistent")


def test_manager_list_workflows(fixtures_dir):
    manager = StorageManager()
    manager.register_provider(FileStorageProvider(fixtures_dir))

    lst = manager.list_workflows()
    assert any(wf["name"] == "TestWorkflow" for wf in lst)


@pytest.mark.asyncio
async def test_manager_reload(fixtures_dir):
    manager = StorageManager()
    manager.register_provider(FileStorageProvider(fixtures_dir))

    total = await manager.reload_async()
    assert total > 0
