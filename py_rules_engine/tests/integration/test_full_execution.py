from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from api.main import create_app
from rules_engine.storage.file_system import FileStorageProvider
from rules_engine.storage.manager import StorageManager


# Provide a sample invalid workflow file to test robustness
@pytest.fixture
def fixtures_dir() -> Path:
    return Path(__file__).parent.parent / "fixtures"


@pytest.fixture
def setup_invalid_fixture(fixtures_dir: Path):
    invalid_file = fixtures_dir / "invalid.json"
    invalid_file.write_text('{"bad": "json"')  # syntax error
    yield
    # Cleanup
    if invalid_file.exists():
        invalid_file.unlink()


@pytest.mark.asyncio
async def test_full_api_execution_flow(fixtures_dir: Path, setup_invalid_fixture):
    # 1. Start App
    manager = StorageManager()
    manager.register_provider(FileStorageProvider(fixtures_dir))
    app = create_app(manager)

    # Trigger lifespan
    manager.load()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        # 2. Check health
        health = await ac.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "healthy"

        # 3. List
        workflows = await ac.get("/workflows")
        assert len(workflows.json()["workflows"]) >= 1

        # 4. Execute Workflow
        payload = {"inputs": {"input1": {"value": 10.0, "active": True, "items": [1]}}}
        exec_res = await ac.post("/execute/TestWorkflow", json=payload)

        assert exec_res.status_code == 200
        exec_data = exec_res.json()
        assert exec_data["correlation_id"] is not None
        assert exec_data["results"][0]["is_success"] is True

        # 5. Admin Reload
        reload = await ac.post("/admin/reload")
        assert reload.status_code == 200
        assert reload.json()["total_loaded"] >= 1
