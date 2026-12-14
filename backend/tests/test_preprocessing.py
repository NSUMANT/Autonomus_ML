from fastapi.testclient import TestClient

CSV = b"name,age,city\nAda,36,NYC\nLin,,NYC\nAda,36,NYC\n"


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _upload(client: TestClient, token: str) -> str:
    response = client.post(
        "/datasets/upload",
        headers=_headers(token),
        files={"file": ("data.csv", CSV, "text/csv")},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_preprocessing_endpoints_work_for_dataset_owner(client: TestClient, register_and_login):
    token, _ = register_and_login("prepowner", "prepowner@example.com")
    headers = _headers(token)
    dataset_id = _upload(client, token)

    profile = client.get(f"/preprocessing/profile/{dataset_id}", headers=headers)
    assert profile.status_code == 200, profile.text
    assert profile.json()["row_count"] == 3
    assert profile.json()["column_count"] == 3

    missing = client.get(f"/preprocessing/missing/{dataset_id}", headers=headers)
    assert missing.status_code == 200, missing.text
    assert missing.json()["total_missing_cells"] == 1

    duplicates = client.get(f"/preprocessing/duplicates/{dataset_id}", headers=headers)
    assert duplicates.status_code == 200, duplicates.text
    assert duplicates.json()["duplicate_rows"] == 1

    outliers = client.post(
        f"/preprocessing/outliers/{dataset_id}",
        headers=headers,
        json={"dataset_id": dataset_id, "columns": ["age"], "method": "iqr", "handling": "none"},
    )
    assert outliers.status_code == 200, outliers.text

    filled = client.post(
        "/preprocessing/missing/apply",
        headers=headers,
        json={"dataset_id": dataset_id, "strategies": {"age": "mean"}},
    )
    assert filled.status_code == 200, filled.text
    assert filled.json()["reports"][0]["missing_count_after"] == 0

    deduped = client.post(
        f"/preprocessing/duplicates/remove?dataset_id={dataset_id}&keep=first",
        headers=headers,
    )
    assert deduped.status_code == 200, deduped.text
    assert deduped.json()["rows_removed"] == 1
    assert deduped.json()["unique_rows"] == 2

    encoded = client.post(
        "/preprocessing/encode",
        headers=headers,
        json={"dataset_id": dataset_id, "columns": ["city"], "encoding_type": "label"},
    )
    assert encoded.status_code == 200, encoded.text

    scaled = client.post(
        "/preprocessing/scale",
        headers=headers,
        json={"dataset_id": dataset_id, "columns": ["age"], "scaler_type": "standard"},
    )
    assert scaled.status_code == 200, scaled.text
    assert scaled.json()["fitted_parameters"][0]["column"] == "age"

    converted = client.post(
        "/preprocessing/convert-type",
        headers=headers,
        json={"dataset_id": dataset_id, "column": "name", "target_type": "string"},
    )
    assert converted.status_code == 200, converted.text
    assert converted.json()["final_dtype"]

    cleaned = client.post(
        "/preprocessing/clean",
        headers=headers,
        json={"dataset_id": dataset_id, "operation": "trim_whitespace", "column": "name", "parameters": {}},
    )
    assert cleaned.status_code == 200, cleaned.text

    pipeline = client.post("/preprocessing/pipeline/create?name=default", headers=headers)
    assert pipeline.status_code == 200, pipeline.text
    assert pipeline.json()["name"] == "default"

    step = client.post(
        "/preprocessing/pipeline/add-step?pipeline_id=default&operation=remove_duplicates",
        headers=headers,
    )
    assert step.status_code == 200, step.text
    assert step.json()["operation"] == "remove_duplicates"

    executed = client.post(
        f"/preprocessing/pipeline/execute?dataset_id={dataset_id}",
        headers=headers,
        json={},
    )
    assert executed.status_code == 200, executed.text

    exported = client.get(f"/preprocessing/export/{dataset_id}", headers=headers)
    assert exported.status_code == 404


def test_preprocessing_rejects_other_users_datasets(client: TestClient, register_and_login):
    alice_token, _ = register_and_login("prepalice", "prepalice@example.com")
    bob_token, _ = register_and_login("prepbob", "prepbob@example.com")
    dataset_id = _upload(client, alice_token)

    response = client.get(f"/preprocessing/profile/{dataset_id}", headers=_headers(bob_token))
    assert response.status_code == 404

    anonymous = client.get(f"/preprocessing/profile/{dataset_id}")
    assert anonymous.status_code == 401
