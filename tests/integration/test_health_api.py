from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_endpoint_returns_ok():
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["app_name"] == "GoldAI"
    assert "timestamp_utc" in data


def test_database_health_endpoint_connects_to_goldai_db():
    response = client.get("/api/v1/health/db")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["database"] == "connected"
    assert data["database_name"] == "GoldAI_DB"


def test_database_health_endpoint_handles_failure_safely(mocker):
    mocker.patch(
        "app.api.health.check_database_connection",
        side_effect=RuntimeError("sensitive connection detail"),
    )
    response = client.get("/api/v1/health/db")
    assert response.status_code == 503
    data = response.json()
    assert data["status"] == "error"
    assert data["database"] == "disconnected"
    assert "sensitive connection detail" not in str(data)
