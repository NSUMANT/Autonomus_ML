from fastapi.testclient import TestClient
from app.core.security import hash_password, verify_password, create_access_token, decode_access_token


def headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def make_jwt(user_id) -> str:
    return create_access_token(user_id)


def test_passwords_are_hashed_and_verifiable():
    password = "strong-pass-123"
    hashed = hash_password(password)
    assert hashed != password
    assert hashed.startswith("$argon2id$")
    assert verify_password(password, hashed)
    assert not verify_password("wrong-password", hashed)


def test_auth_register_login_me_and_duplicate_email(client: TestClient, register_and_login):
    token, user = register_and_login("Alice", "ALICE@example.com")
    assert user["username"] == "Alice"
    assert user["email"] == "alice@example.com"
    assert "hashed_password" not in user

    current = client.get("/auth/me", headers=headers(token))
    assert current.status_code == 200
    assert current.json()["id"] == user["id"]
    assert "hashed_password" not in current.json()

    duplicate = client.post("/auth/register", json={"username": "Other", "email": "alice@example.com", "password": "strong-pass-123"})
    assert duplicate.status_code == 409
    bad_password = client.post("/auth/login", json={"email": "alice@example.com", "password": "wrong-password"})
    assert bad_password.status_code == 401


def test_auth_required_and_malformed_token_rejected(client: TestClient):
    assert client.get("/auth/me").status_code == 401
    assert client.get("/datasets").status_code == 401
    assert client.get("/datasets", headers=headers("broken.token.value")).status_code == 401


def test_dataset_owner_can_upload_list_detail_download_and_delete(client: TestClient, register_and_login):
    token, _ = register_and_login("Alice", "alice@example.com")
    uploaded = client.post(
        "/datasets/upload",
        headers=headers(token),
        files={"file": ("customers.csv", b"name,age\nAda,36\nLin,28\n", "text/csv")},
    )
    assert uploaded.status_code == 201, uploaded.text
    dataset = uploaded.json()
    assert dataset["original_filename"] == "customers.csv"
    assert dataset["row_count"] == 2
    assert dataset["column_count"] == 2
    assert [column["name"] for column in dataset["columns"]] == ["name", "age"]
    assert dataset["columns"][0]["missing_count"] == 0
    assert dataset["columns"][0]["unique_count"] == 2
    assert "storage_key" not in dataset and "file_path" not in dataset

    listed = client.get("/datasets", headers=headers(token))
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
    assert listed.json()["items"][0]["id"] == dataset["id"]
    assert "rows" not in listed.json()["items"][0]

    detail = client.get(f"/datasets/{dataset['id']}", headers=headers(token))
    assert detail.status_code == 200
    downloaded = client.get(f"/datasets/{dataset['id']}/file", headers=headers(token))
    assert downloaded.status_code == 200
    assert downloaded.content == b"name,age\nAda,36\nLin,28\n"
    assert downloaded.headers["cache-control"] == "private, no-store"
    assert "customers.csv" in downloaded.headers["content-disposition"]

    deleted = client.delete(f"/datasets/{dataset['id']}", headers=headers(token))
    assert deleted.status_code == 204
    assert client.get("/datasets", headers=headers(token)).json()["count"] == 0
    assert client.get(f"/datasets/{dataset['id']}", headers=headers(token)).status_code == 404


def test_dataset_preview_is_owner_scoped_and_returns_bounded_csv_pages(client: TestClient, register_and_login):
    token, _ = register_and_login("preview-owner", "preview-owner@example.com")
    other_token, _ = register_and_login("preview-other", "preview-other@example.com")
    uploaded = client.post(
        "/datasets/upload",
        headers=headers(token),
        files={"file": ("quoted.csv", b"id,label\n1,first\n2,\"second, value\"\n3,\n4,last\n", "text/csv")},
    )
    assert uploaded.status_code == 201, uploaded.text
    dataset_id = uploaded.json()["id"]

    first = client.get(f"/datasets/{dataset_id}/preview?offset=0&limit=2", headers=headers(token))
    assert first.status_code == 200, first.text
    assert first.json()["filename"] == "quoted.csv"
    assert first.json()["total_rows"] == 4
    assert first.json()["rows"] == [["1", "first"], ["2", "second, value"]]
    assert first.json()["has_more"] is True

    second = client.get(f"/datasets/{dataset_id}/preview?offset=2&limit=2", headers=headers(token))
    assert second.status_code == 200, second.text
    assert second.json()["rows"] == [["3", None], ["4", "last"]]
    assert second.json()["has_more"] is False
    assert client.get(f"/datasets/{dataset_id}/preview", headers=headers(other_token)).status_code == 404
    assert client.get(f"/datasets/{dataset_id}/preview?offset=-1", headers=headers(token)).status_code == 422
    assert client.get(f"/datasets/{dataset_id}/preview?limit=101", headers=headers(token)).status_code == 422


def test_dataset_records_and_files_are_isolated_between_users(client: TestClient, register_and_login):
    alice_token, _ = register_and_login("Alice", "alice@example.com")
    bob_token, _ = register_and_login("Bob", "bob@example.com")
    response = client.post(
        "/datasets/upload",
        headers=headers(alice_token),
        files={"file": ("private.csv", b"value\nsecret\n", "text/csv")},
    )
    dataset_id = response.json()["id"]

    assert client.get("/datasets", headers=headers(bob_token)).json() == {"items": [], "count": 0}
    assert client.get(f"/datasets/{dataset_id}", headers=headers(bob_token)).status_code == 404
    assert client.get(f"/datasets/{dataset_id}/file", headers=headers(bob_token)).status_code == 404
    assert client.delete(f"/datasets/{dataset_id}", headers=headers(bob_token)).status_code == 404
    assert client.get(f"/datasets/{dataset_id}/file", headers=headers(alice_token)).status_code == 200


def test_upload_rejects_invalid_and_oversized_csv(client: TestClient, register_and_login, monkeypatch):
    from app.core.config import settings

    token, _ = register_and_login("Alice", "alice@example.com")
    invalid_extension = client.post(
        "/datasets/upload", headers=headers(token), files={"file": ("data.txt", b"a\n1\n", "text/plain")}
    )
    assert invalid_extension.status_code == 400

    malformed = client.post(
        "/datasets/upload", headers=headers(token), files={"file": ("data.csv", b"\xff\xfeinvalid", "text/csv")}
    )
    assert malformed.status_code == 400

    monkeypatch.setattr(settings, "max_upload_size_bytes", 4)
    oversized = client.post(
        "/datasets/upload", headers=headers(token), files={"file": ("large.csv", b"a,b\n1,2\n", "text/csv")}
    )
    assert oversized.status_code == 413


def test_unknown_email_rejection(client: TestClient):
    """Login with an email that was never registered should fail."""
    bad_login = client.post(
        "/auth/login", json={"email": "nonexistent@example.com", "password": "strong-pass-123"}
    )
    assert bad_login.status_code == 401


def test_expired_jwt_rejection(client: TestClient):
    """Expired JWT should be rejected on /auth/me."""
    from datetime import datetime, timedelta, timezone
    import jwt

    # Register and login to get a token
    client.post(
        "/auth/register", json={"username": "JWT", "email": "jwt@example.com", "password": "strong-pass-123"}
    )
    login = client.post(
        "/auth/login", json={"email": "jwt@example.com", "password": "strong-pass-123"}
    )
    token = login.json()["access_token"]

    # Manually set the token's exp to past using direct JWT decode/encode
    decoded = jwt.decode(token, "unit-test-secret-key-which-is-at-least-32-chars", algorithms=["HS256"])
    expired_token = jwt.encode(
        {**decoded, "exp": datetime.now(timezone.utc) - timedelta(hours=1)},
        "unit-test-secret-key-which-is-at-least-32-chars",
        algorithm="HS256",
    )

    me = client.get("/auth/me", headers=headers(expired_token))
    assert me.status_code == 401


def test_cross_user_dataset_download_rejection(client: TestClient, register_and_login):
    """User B cannot download User A's dataset file."""
    alice_token, _ = register_and_login("Alice", "alice@example.com")
    bob_token, _ = register_and_login("Bob", "bob@example.com")

    # Alice uploads a dataset
    uploaded = client.post(
        "/datasets/upload",
        headers=headers(alice_token),
        files={"file": ("private.csv", b"value\nsecret\n", "text/csv")},
    )
    dataset_id = uploaded.json()["id"]

    # Bob tries to download Alice's file
    downloaded = client.get(
        f"/datasets/{dataset_id}/file", headers=headers(bob_token)
    )
    assert downloaded.status_code == 404


def test_cross_user_dataset_delete_rejection(client: TestClient, register_and_login):
    """User B cannot delete User A's dataset."""
    alice_token, _ = register_and_login("Alice", "alice@example.com")
    bob_token, _ = register_and_login("Bob", "bob@example.com")

    # Alice uploads a dataset
    uploaded = client.post(
        "/datasets/upload",
        headers=headers(alice_token),
        files={"file": ("private.csv", b"value\nsecret\n", "text/csv")},
    )
    dataset_id = uploaded.json()["id"]

    # Bob tries to delete Alice's dataset
    deleted = client.delete(
        f"/datasets/{dataset_id}", headers=headers(bob_token)
    )
    assert deleted.status_code == 404
    # Dataset still exists for Alice
    assert client.get(f"/datasets/{dataset_id}", headers=headers(alice_token)).status_code == 200
