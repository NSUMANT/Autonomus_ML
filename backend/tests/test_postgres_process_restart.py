import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select

from app.core.database import SessionLocal
from app.models import User


pytestmark = pytest.mark.skipif(
    not os.getenv("POSTGRES_TEST_DATABASE_URL"),
    reason="Set POSTGRES_TEST_DATABASE_URL to a migrated PostgreSQL database to run process-restart integration coverage.",
)


def _start_api(backend_dir: Path, env: dict[str, str], port: int) -> subprocess.Popen:
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=backend_dir,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        if process.poll() is not None:
            raise RuntimeError("FastAPI exited before becoming ready")
        try:
            if httpx.get(base_url, timeout=0.5).status_code == 200:
                return process
        except httpx.HTTPError:
            time.sleep(0.2)
    process.terminate()
    raise RuntimeError("FastAPI did not start before the timeout")


def _stop_api(process: subprocess.Popen) -> None:
    process.terminate()
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def test_users_share_owned_datasets_across_api_process_restart(tmp_path: Path):
    backend_dir = Path(__file__).resolve().parents[1]
    database_url = os.environ["POSTGRES_TEST_DATABASE_URL"]
    port = 18763
    base_url = f"http://127.0.0.1:{port}"
    secret = os.getenv("JWT_SECRET_KEY", "integration-test-secret-key-at-least-32-characters")
    owner_email = f"owner-{uuid.uuid4()}@example.com"
    other_email = f"other-{uuid.uuid4()}@example.com"
    env = os.environ.copy()
    env.update({
        "DATABASE_URL": database_url,
        "JWT_SECRET_KEY": secret,
        "UPLOAD_DIR": str(tmp_path / "persistent-uploads"),
        "CORS_ORIGINS_RAW": "http://localhost:5173",
    })

    process = None
    try:
        process = _start_api(backend_dir, env, port)
        with httpx.Client(base_url=base_url, timeout=10) as client:
            owner_registration = client.post("/auth/register", json={"username": "Owner", "email": owner_email, "password": "strong-pass-123"})
            assert owner_registration.status_code == 201, owner_registration.text
            owner_login = client.post("/auth/login", json={"email": owner_email, "password": "strong-pass-123"})
            owner_token = owner_login.json()["access_token"]

            other_registration = client.post("/auth/register", json={"username": "Other", "email": other_email, "password": "strong-pass-456"})
            assert other_registration.status_code == 201, other_registration.text
            other_login = client.post("/auth/login", json={"email": other_email, "password": "strong-pass-456"})
            other_token = other_login.json()["access_token"]

            original_csv = b"customer,spend\nAda,120\nLin,85\n"
            uploaded = client.post(
                "/datasets/upload",
                headers={"Authorization": f"Bearer {owner_token}"},
                files={"file": ("customers.csv", original_csv, "text/csv")},
            )
            assert uploaded.status_code == 201, uploaded.text
            dataset_id = uploaded.json()["id"]
            assert client.get("/datasets", headers={"Authorization": f"Bearer {owner_token}"}).json()["count"] == 1
            assert client.get("/datasets", headers={"Authorization": f"Bearer {other_token}"}).json()["count"] == 0
            assert client.get(f"/datasets/{dataset_id}", headers={"Authorization": f"Bearer {other_token}"}).status_code == 404
            assert client.get(f"/datasets/{dataset_id}/file", headers={"Authorization": f"Bearer {other_token}"}).status_code == 404
            assert client.delete(f"/datasets/{dataset_id}", headers={"Authorization": f"Bearer {other_token}"}).status_code == 404

        _stop_api(process)
        process = _start_api(backend_dir, env, port)
        with httpx.Client(base_url=base_url, timeout=10) as client:
            owner_login = client.post("/auth/login", json={"email": owner_email, "password": "strong-pass-123"})
            assert owner_login.status_code == 200, owner_login.text
            owner_token = owner_login.json()["access_token"]
            listing = client.get("/datasets", headers={"Authorization": f"Bearer {owner_token}"})
            assert listing.status_code == 200
            assert [item["id"] for item in listing.json()["items"]] == [dataset_id]
            downloaded = client.get(f"/datasets/{dataset_id}/file", headers={"Authorization": f"Bearer {owner_token}"})
            assert downloaded.status_code == 200
            assert downloaded.content == original_csv
    finally:
        if process is not None:
            _stop_api(process)
        with SessionLocal() as db:
            for email in (owner_email, other_email):
                user = db.scalar(select(User).where(User.email == email))
                if user is not None:
                    db.delete(user)
            db.commit()
