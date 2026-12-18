from unittest.mock import Mock

from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.api.dependencies import get_db
from app.main import app


def test_readiness_identifies_service_and_checks_database(client: TestClient):
    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "service": "autonomousml-api",
        "api_version": "1",
        "dependencies": {"database": "available"},
    }


def test_readiness_reports_database_unavailable(client: TestClient):
    db = Mock()
    db.execute.side_effect = OperationalError("SELECT 1", {}, OSError("database down"))

    def unavailable_database():
        yield db

    app.dependency_overrides[get_db] = unavailable_database
    try:
        response = client.get("/health/ready")
    finally:
        app.dependency_overrides.pop(get_db, None)

    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "database_unavailable"
