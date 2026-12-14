"""Regression coverage for the preprocessing encoding, scaling and auto-mode fixes."""

import io
import math

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from ml_engine.preprocessing.engine import (
    ProfilingError,
    apply_onehot_encoding,
    apply_scaling_per_column,
    compute_scaler_params,
)


ENCODING_CSV = (
    "id,city,color,age\n"
    "1,NYC,red,10\n"
    "2,Paris,blue,20\n"
    "3,NYC,,30\n"
    "4,,green,40\n"
)


def _auth(client: TestClient, username: str):
    email = f"{username}@example.com"
    reg = client.post(
        "/auth/register",
        json={"username": username, "email": email, "password": "strong-pass-123"},
    )
    assert reg.status_code == 201, reg.text
    login = client.post("/auth/login", json={"email": email, "password": "strong-pass-123"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


def _upload(client: TestClient, headers: dict, content: str, name: str = "data.csv") -> str:
    response = client.post(
        "/datasets/upload",
        headers=headers,
        files={"file": (name, io.BytesIO(content.encode("utf-8")), "text/csv")},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _apply(client: TestClient, headers: dict, dataset_id: str, **payload):
    body = {"dataset_id": dataset_id, **payload}
    return client.post(f"/preprocessing/sessions/{dataset_id}/apply", headers=headers, json=body)


def _preview(client: TestClient, headers: dict, dataset_id: str) -> dict:
    response = client.get(f"/preprocessing/sessions/{dataset_id}/preview", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _recommended_steps(profile: dict) -> list[dict]:
    steps: list[dict] = []
    seen: set[tuple] = set()
    for issue in profile["quality_issues"]:
        for step in issue.get("recommended_steps", []):
            key = (step["operation"], str(step.get("column")), repr(step.get("parameters", {})))
            if key not in seen:
                seen.add(key)
                steps.append(step)
    return steps


def test_onehot_encodes_multiple_columns_and_preserves_unrelated_columns(client: TestClient):
    headers = _auth(client, "onehot_multi")
    dataset_id = _upload(client, headers, ENCODING_CSV)

    response = _apply(
        client,
        headers,
        dataset_id,
        step_id="onehot-1",
        operation="onehot_encode",
        column=["city", "color"],
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["column"] == ["city", "color"]
    assert body["status"] == "applied"
    assert body["cols_after"] > body["cols_before"]

    preview = _preview(client, headers, dataset_id)
    names = {column["name"] for column in preview["columns"]}
    assert {"id", "age"} <= names
    assert "city" not in names and "color" not in names
    assert {
        "city_NYC", "city_Paris", "city_missing",
        "color_red", "color_blue", "color_green", "color_missing",
    } <= names

    rows = {row["id"]: row for row in preview["preview_rows"]}
    assert rows[1]["city_NYC"] == 1 and rows[1]["city_Paris"] == 0
    assert rows[2]["city_Paris"] == 1
    assert rows[4]["city_missing"] == 1
    assert rows[1]["color_red"] == 1 and rows[1]["color_blue"] == 0
    assert rows[3]["color_missing"] == 1
    assert rows[4]["color_green"] == 1
    # Untouched numerical/identifier columns keep their values.
    assert [rows[i]["age"] for i in (1, 2, 3, 4)] == [10, 20, 30, 40]

    # Undo restores the original columns, redo applies the encoding again.
    undone = client.post(f"/preprocessing/sessions/{dataset_id}/undo", headers=headers)
    assert undone.status_code == 200, undone.text
    restored = {column["name"] for column in _preview(client, headers, dataset_id)["columns"]}
    assert {"city", "color"} <= restored

    redone = client.post(f"/preprocessing/sessions/{dataset_id}/redo", headers=headers)
    assert redone.status_code == 200, redone.text
    reencoded = {column["name"] for column in _preview(client, headers, dataset_id)["columns"]}
    assert "city_NYC" in reencoded and "city" not in reencoded


def test_encoding_endpoint_encodes_multiple_columns_and_returns_json_safe_reports(client: TestClient):
    headers = _auth(client, "encode_endpoint")
    dataset_id = _upload(client, headers, ENCODING_CSV)

    onehot = client.post(
        "/preprocessing/encode",
        headers=headers,
        json={
            "dataset_id": dataset_id,
            "columns": ["city", "color"],
            "encoding_type": "onehot",
        },
    )
    assert onehot.status_code == 200, onehot.text
    body = onehot.json()
    assert body["columns_encoded"] == 2
    assert {"city_NYC", "city_Paris", "color_red", "color_green"} <= set(body["new_columns"])
    assert len(body["reports"]) == 2
    assert all(report["encoding_type"] == "onehot" for report in body["reports"])

    for encoding_type in ("label", "ordinal"):
        response = client.post(
            "/preprocessing/encode",
            headers=headers,
            json={
                "dataset_id": dataset_id,
                "columns": ["city", "color"],
                "encoding_type": encoding_type,
            },
        )
        assert response.status_code == 200, response.text
        reports = response.json()["reports"]
        assert [report["column"] for report in reports] == ["city", "color"]
        assert all(report["encoding_type"] == encoding_type for report in reports)
        # Reports must survive JSON round-tripping (no fitted objects).
        assert all("mapping" in report for report in reports)


def test_onehot_handles_unseen_categories_and_missing_values():
    frame = pd.DataFrame({"city": ["NYC", "Paris"]})
    encoded, mappings = apply_onehot_encoding(
        frame, "city", categories=["NYC", "Paris"]
    )
    assert list(encoded.columns) == ["city_NYC", "city_Paris"]
    assert len(mappings) == 2

    unseen = pd.DataFrame({"city": ["Berlin"]})
    encoded_unseen, _ = apply_onehot_encoding(
        unseen, "city", categories=["NYC", "Paris"]
    )
    assert encoded_unseen.iloc[0].tolist() == [0, 0]

    missing = pd.DataFrame({"city": ["NYC", None]})
    encoded_missing, _ = apply_onehot_encoding(missing, "city")
    assert list(encoded_missing.columns) == ["city_NYC", "city_missing"]
    assert encoded_missing["city_missing"].tolist() == [0, 1]


def test_encoding_refuses_to_encode_the_target_column():
    frame = pd.DataFrame({"target": ["yes", "no"], "feature": ["a", "b"]})
    with pytest.raises(ProfilingError):
        apply_onehot_encoding(frame, "target", target_column="target")


def test_every_scaler_produces_finite_values_and_reusable_state():
    series = pd.Series([1.0, 2.0, 4.0, None])
    for scaler_type in ("standard", "minmax", "robust", "maxabs", "normalize"):
        state = compute_scaler_params(series, scaler_type)
        transformed = apply_scaling_per_column(
            pd.DataFrame({"value": series}), ["value"], scaler_type
        )[0]["value"]
        assert transformed.notna().sum() == 3, scaler_type
        assert all(math.isfinite(value) for value in transformed.dropna()), scaler_type

    minmax = apply_scaling_per_column(pd.DataFrame({"value": series}), ["value"], "minmax")[0]["value"]
    assert minmax.min() == pytest.approx(0.0)
    assert minmax.max() == pytest.approx(1.0)

    maxabs = apply_scaling_per_column(pd.DataFrame({"value": series}), ["value"], "maxabs")[0]["value"]
    assert maxabs.abs().max() == pytest.approx(1.0)

    normalized = apply_scaling_per_column(pd.DataFrame({"value": series}), ["value"], "normalize")[0]["value"]
    assert float((normalized.dropna() ** 2).sum()) ** 0.5 == pytest.approx(1.0)


def test_scale_endpoint_scales_multiple_columns_for_all_scalers(client: TestClient):
    csv = "a,b,c\n1,10,x\n2,20,y\n3,40,z\n4,80,w\n"
    for scaler_type in ("standard", "minmax", "robust", "maxabs", "normalize"):
        headers = _auth(client, f"scale_{scaler_type}")
        dataset_id = _upload(client, headers, csv)
        response = client.post(
            "/preprocessing/scale",
            headers=headers,
            json={"dataset_id": dataset_id, "columns": ["a", "b"], "scaler_type": scaler_type},
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert [item["column"] for item in body["fitted_parameters"]] == ["a", "b"]

        applied = _apply(
            client,
            headers,
            dataset_id,
            step_id=f"scale-{scaler_type}",
            operation="scale",
            column=["a", "b"],
            parameters={"scaler_type": scaler_type},
        )
        assert applied.status_code == 201, applied.text
        assert applied.json()["cols_after"] == applied.json()["cols_before"]


def test_profile_no_longer_exposes_a_composite_quality_score(client: TestClient):
    headers = _auth(client, "no_quality_score")
    dataset_id = _upload(client, headers, "a,b\n1,x\n, x\n2,y\n")

    response = client.get(f"/preprocessing/profile/{dataset_id}", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    # The deprecated field is absent or explicitly null, never computed.
    assert body.get("quality_score") is None
    assert "quality_score" not in {key for key in body if body[key] is not None}
    # The remaining actionable profiling data is still present.
    assert body["missing_cells"] == 1
    assert body["duplicate_rows"] == 0
    assert body["quality_issues"]
    assert body["columns"][0]["dtype"]


def test_automatic_mode_applies_recommendations_saves_version_and_supports_undo_redo(client: TestClient):
    headers = _auth(client, "auto_mode")
    csv = "a,b,c\n1,x,5\n, x,5\n2,y,5\n2,y,5\n3,z,5\n"
    dataset_id = _upload(client, headers, csv)

    profile_response = client.get(f"/preprocessing/sessions/{dataset_id}/profile", headers=headers)
    assert profile_response.status_code == 200, profile_response.text
    steps = _recommended_steps(profile_response.json())
    assert steps, "expected recommendations for a dirty dataset"

    response = client.post(
        f"/preprocessing/sessions/{dataset_id}/apply-batch",
        headers=headers,
        json={"dataset_id": dataset_id, "steps": steps, "save_version": True},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["applied_count"] == len(steps)
    assert body["failed_count"] == 0
    assert all(operation["status"] == "applied" for operation in body["operations"])
    assert body["version"] is not None
    assert body["version"]["row_count"] == body["rows_after"]

    # The working state was refreshed and the issues were resolved.
    latest = client.get(f"/preprocessing/sessions/{dataset_id}/profile", headers=headers)
    assert latest.status_code == 200, latest.text
    assert latest.json()["missing_cells"] == 0
    assert latest.json()["duplicate_rows"] == 0
    assert latest.json()["constant_columns"] == []

    # The original dataset is untouched; the processed version is a separate row.
    original = client.get(f"/datasets/{dataset_id}", headers=headers)
    assert original.status_code == 200, original.text
    assert original.json()["row_count"] == 5
    assert original.json()["column_count"] == 3

    versions = client.get(f"/preprocessing/versions/{dataset_id}", headers=headers)
    assert versions.status_code == 200, versions.text
    assert any(item["id"] == body["version"]["id"] for item in versions.json()["items"])

    # Undo removes the final operation (constant-column removal), redo re-applies it.
    undone = client.post(f"/preprocessing/sessions/{dataset_id}/undo", headers=headers)
    assert undone.status_code == 200, undone.text
    assert undone.json()["working_column_count"] == 3
    redone = client.post(f"/preprocessing/sessions/{dataset_id}/redo", headers=headers)
    assert redone.status_code == 200, redone.text
    assert redone.json()["working_column_count"] == 2


def test_automatic_batch_reports_failed_steps_and_applies_the_rest(client: TestClient):
    headers = _auth(client, "auto_failure")
    csv = "a,b,c\n1,x,5\n, x,5\n2,y,5\n2,y,5\n3,z,5\n"
    dataset_id = _upload(client, headers, csv)

    steps = [
        {"operation": "impute_missing", "column": "a", "parameters": {"strategy": "median"}},
        {"operation": "drop_column", "column": "does_not_exist", "parameters": {}},
        {"operation": "onehot_encode", "column": "b", "parameters": {}},
    ]
    response = client.post(
        f"/preprocessing/sessions/{dataset_id}/apply-batch",
        headers=headers,
        json={"dataset_id": dataset_id, "steps": steps, "save_version": True},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["applied_count"] == 2
    assert body["failed_count"] == 1
    assert [operation["status"] for operation in body["operations"]] == ["applied", "failed", "applied"]
    assert "does_not_exist" in (body["operations"][1]["error"] or "")
    assert body["version"] is not None

    # Only the successful steps are recorded for undo/redo.
    session = client.get(f"/preprocessing/sessions/{dataset_id}", headers=headers)
    assert session.status_code == 200, session.text
    applied = [op for op in session.json()["operations"] if op["status"] in ("applied", "reapplied")]
    assert len(applied) == 2
    assert all(op["operation"] != "drop_column" for op in applied)


def test_automatic_batch_with_only_failures_leaves_session_untouched(client: TestClient):
    headers = _auth(client, "auto_all_failed")
    dataset_id = _upload(client, headers, "a,b\n1,x\n2,y\n")

    response = client.post(
        f"/preprocessing/sessions/{dataset_id}/apply-batch",
        headers=headers,
        json={
            "dataset_id": dataset_id,
            "steps": [{"operation": "drop_column", "column": "missing", "parameters": {}}],
            "save_version": True,
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["applied_count"] == 0
    assert body["failed_count"] == 1
    assert body["version"] is None
    assert body["cursor_index"] == -1

    session = client.get(f"/preprocessing/sessions/{dataset_id}", headers=headers)
    assert session.status_code == 200, session.text
    assert session.json()["current_cursor_index"] == -1


def test_encoding_and_scaling_reject_incompatible_and_identifier_columns(client: TestClient):
    headers = _auth(client, "type_validation")
    rows = "\n".join(f"{i},{i},cat_{i},2024-01-{i:02d}" for i in range(1, 11))
    csv = "num,id,code,when\n" + rows + "\n"
    dataset_id = _upload(client, headers, csv)

    # Numeric and datetime columns cannot be encoded as categorical features.
    for column in ("num", "when"):
        response = _apply(
            client, headers, dataset_id,
            step_id=f"encode-{column}", operation="onehot_encode", column=column,
        )
        assert response.status_code == 422, response.text
        assert "cannot be encoded" in response.json()["detail"]

    # Unique free-text and numeric identifier-like columns are rejected.
    for column, expected in (("code", "identifier"), ("id", "cannot be encoded")):
        response = _apply(
            client, headers, dataset_id,
            step_id=f"encode-id-{column}", operation="label_encode", column=column,
        )
        assert response.status_code == 422, response.text
        assert expected in response.json()["detail"].lower()

    # Non-numeric, datetime, and identifier columns cannot be scaled.
    for column in ("code", "when", "id"):
        response = client.post(
            "/preprocessing/scale",
            headers=headers,
            json={"dataset_id": dataset_id, "columns": [column], "scaler_type": "standard"},
        )
        assert response.status_code == 422, response.text


def test_high_cardinality_onehot_requires_explicit_confirmation(client: TestClient):
    headers = _auth(client, "high_cardinality")
    rows = "\n".join(f"cat_{i % 25},{i}" for i in range(30))
    dataset_id = _upload(client, headers, "category,num\n" + rows + "\n")

    blocked = _apply(
        client, headers, dataset_id,
        step_id="onehot-high-card", operation="onehot_encode", column="category",
    )
    assert blocked.status_code == 422, blocked.text
    detail = blocked.json()["detail"]
    assert "unique categories" in detail and "allow_high_cardinality" in detail
    # The rejected request must not touch the session.
    session = client.get(f"/preprocessing/sessions/{dataset_id}", headers=headers)
    assert session.json()["current_cursor_index"] == -1

    allowed = _apply(
        client, headers, dataset_id,
        step_id="onehot-high-card-confirmed", operation="onehot_encode", column="category",
        parameters={"allow_high_cardinality": True},
    )
    assert allowed.status_code == 201, allowed.text
    body = allowed.json()
    assert body["cols_before"] == 2
    # 25 category indicators + the untouched numeric column.
    assert body["cols_after"] == 26
    names = {column["name"] for column in _preview(client, headers, dataset_id)["columns"]}
    assert "category_cat_0" in names and "num" in names and "category" not in names


def test_repeated_apply_with_same_step_id_is_idempotent(client: TestClient):
    headers = _auth(client, "idempotent_apply")
    dataset_id = _upload(client, headers, ENCODING_CSV)

    first = _apply(
        client, headers, dataset_id,
        step_id="stable-step", operation="onehot_encode", column="city",
    )
    assert first.status_code == 201, first.text
    first_body = first.json()

    second = _apply(
        client, headers, dataset_id,
        step_id="stable-step", operation="onehot_encode", column="city",
    )
    assert second.status_code == 201, second.text
    second_body = second.json()
    assert second_body["operation_id"] == first_body["operation_id"]
    assert second_body["cursor_index"] == first_body["cursor_index"] == 0

    session = client.get(f"/preprocessing/sessions/{dataset_id}", headers=headers)
    assert session.status_code == 200, session.text
    assert len(session.json()["operations"]) == 1
    names = [column["name"] for column in _preview(client, headers, dataset_id)["columns"]]
    assert names.count("city_NYC") == 1


def test_batch_duplicate_step_ids_are_skipped_once(client: TestClient):
    headers = _auth(client, "batch_duplicate")
    dataset_id = _upload(client, headers, ENCODING_CSV)
    duplicate = {
        "operation": "onehot_encode",
        "column": "city",
        "parameters": {},
        "step_id": "same-step",
    }
    response = client.post(
        f"/preprocessing/sessions/{dataset_id}/apply-batch",
        headers=headers,
        json={"dataset_id": dataset_id, "steps": [duplicate, duplicate], "save_version": True},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["applied_count"] == 1
    assert body["failed_count"] == 0
    assert [operation["status"] for operation in body["operations"]] == ["applied", "skipped"]
    session = client.get(f"/preprocessing/sessions/{dataset_id}", headers=headers)
    assert len([op for op in session.json()["operations"] if op["status"] == "applied"]) == 1


def test_scaling_updates_selected_columns_and_preserves_the_rest(client: TestClient):
    headers = _auth(client, "scale_preserve")
    dataset_id = _upload(client, headers, "a,b,c\n1,10,100\n2,20,200\n3,30,300\n4,40,400\n")
    response = _apply(
        client, headers, dataset_id,
        step_id="scale-a", operation="scale", column="a", parameters={"scaler_type": "minmax"},
    )
    assert response.status_code == 201, response.text
    rows = _preview(client, headers, dataset_id)["preview_rows"]
    assert [row["a"] for row in rows] == pytest.approx([0.0, 1 / 3, 2 / 3, 1.0])
    assert [row["b"] for row in rows] == [10, 20, 30, 40]
    assert [row["c"] for row in rows] == [100, 200, 300, 400]
