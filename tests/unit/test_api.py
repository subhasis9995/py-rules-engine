from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from api.main import create_app
from rules_engine.storage.file_system import FileStorageProvider
from rules_engine.storage.manager import StorageManager


@pytest.fixture
def api_client(fixtures_dir: Path) -> TestClient:
    manager = StorageManager()
    manager.register_provider(FileStorageProvider(fixtures_dir))
    app = create_app(manager)
    # Trigger lifespan startup code manually for TestClient
    manager.load()
    return TestClient(app)


def test_health_endpoint(api_client: TestClient):
    response = api_client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "healthy"


def test_workflows_endpoint(api_client: TestClient):
    response = api_client.get("/workflows")
    assert response.status_code == 200
    data = response.json()
    assert any(w["name"] == "TestWorkflow" for w in data["workflows"])


def test_execute_workflow(api_client: TestClient):
    payload = {"inputs": {"input1": {"value": 10.0, "active": True, "items": [1]}}}
    response = api_client.post("/execute/TestWorkflow", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert data["workflow_name"] == "TestWorkflow"
    assert len(data["results"]) == 2
    assert data["results"][0]["is_success"] is True


def test_execute_missing_workflow(api_client: TestClient):
    response = api_client.post("/execute/BadWorkflow", json={"inputs": {}})
    assert response.status_code == 404
    assert response.json()["error_code"] == "RE_101"


def test_reload_endpoint(api_client: TestClient):
    response = api_client.post("/admin/reload")
    assert response.status_code == 200
    assert response.json()["total_loaded"] > 0
