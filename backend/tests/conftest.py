import os
from pathlib import Path

os.environ.setdefault("DATABASE_URL", os.getenv("POSTGRES_TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:"))
os.environ.setdefault("JWT_SECRET_KEY", "unit-test-secret-key-which-is-at-least-32-chars")
os.environ.setdefault("UPLOAD_DIR", "./test-uploads")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.dependencies import get_db
from app.core import database
from app.core.database import Base
from app.main import app
from app import models  # noqa: F401
from app.core.config import settings


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(settings, "upload_dir", tmp_path / "uploads")
    # Background training tasks open their own session; point that factory at
    # the same in-memory database used by the request dependency override.
    monkeypatch.setattr(database, "SessionLocal", TestingSession)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def register_and_login(client: TestClient):
    def make_user(username: str, email: str, password: str = "strong-pass-123") -> tuple[str, dict]:
        registered = client.post("/auth/register", json={"username": username, "email": email, "password": password})
        assert registered.status_code == 201, registered.text
        login = client.post("/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200, login.text
        token = login.json()["access_token"]
        return token, login.json()["user"]

    return make_user
