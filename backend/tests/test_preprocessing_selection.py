"""Coverage for explicit column selection and automatic-mode issue selection.

These tests exercise the backend contract the UI relies on: multi-column
operations, optional duplicate comparison subsets, per-step validation errors,
and idempotent automatic-mode batches.
"""

import io

from fastapi.testclient import TestClient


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


def _preview(client: TestClient, headers: dict, dataset_id: str) -> dict:
    response = client.get(f"/preprocessing/sessions/{dataset_id}/preview", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _profile(client: TestClient, headers: dict, dataset_id: str) -> dict:
    response = client.get(f"/preprocessing/sessions/{dataset_id}/profile", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def _apply_batch(client: TestClient, headers: dict, dataset_id: str, steps: list[dict]) -> dict:
    response = client.post(
        f"/preprocessing/sessions/{dataset_id}/apply-batch",
        headers=headers,
        json={"dataset_id": dataset_id, "steps": steps, "save_version": False},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _issue(profile: dict, code: str) -> dict | None:
    return next((issue for issue in profile["quality_issues"] if issue["code"] == code), None)


def test_multi_column_outlier_handling_only_changes_selected_columns(client: TestClient):
    headers = _auth(client, "sel_outlier")
    dataset_id = _upload(
        client,
        headers,
        "a,b\n1,1\n2,2\n3,3\n4,4\n5,5\n6,6\n7,7\n8,8\n9,9\n1000,1000\n",
    )

    result = _apply_batch(
        client,
        headers,
        dataset_id,
        [
            {
                "step_id": "cap-a",
                "operation": "handle_outliers",
                "column": ["a"],
                "parameters": {"method": "iqr", "threshold": 1.5, "handling": "cap"},
            }
        ],
    )
    assert result["applied_count"] == 1, result
    assert result["failed_count"] == 0, result

    preview = _preview(client, headers, dataset_id)
    values_a = [row["a"] for row in preview["preview_rows"]]
    values_b = [row["b"] for row in preview["preview_rows"]]
    # Column a is capped; column b is untouched and still contains the outlier.
    assert max(values_a) < 1000, values_a
    assert max(values_b) == 1000, values_b


def test_multi_column_trim_whitespace_cleans_every_selected_column(client: TestClient):
    headers = _auth(client, "sel_trim")
    dataset_id = _upload(client, headers, 'a,b\n"  x  ","  y  "\n" z "," w "\n')

    result = _apply_batch(
        client,
        headers,
        dataset_id,
        [
            {
                "step_id": "trim-both",
                "operation": "trim_whitespace",
                "column": ["a", "b"],
                "parameters": {},
            }
        ],
    )
    assert result["applied_count"] == 1, result
    preview = _preview(client, headers, dataset_id)
    assert [row["a"] for row in preview["preview_rows"]] == ["x", "z"]
    assert [row["b"] for row in preview["preview_rows"]] == ["y", "w"]


def test_duplicate_removal_honours_selected_comparison_columns(client: TestClient):
    headers = _auth(client, "sel_dupes")
    dataset_id = _upload(client, headers, "a,b\n1,x\n1,y\n2,z\n")

    result = _apply_batch(
        client,
        headers,
        dataset_id,
        [
            {
                "step_id": "dupes-a",
                "operation": "remove_duplicates",
                "parameters": {"keep": "first", "subset": ["a"]},
            }
        ],
    )
    assert result["applied_count"] == 1, result
    assert result["rows_before"] == 3
    assert result["rows_after"] == 2

    preview = _preview(client, headers, dataset_id)
    assert preview["working_row_count"] == 2
    assert [row["b"] for row in preview["preview_rows"]] == ["x", "z"]


def test_duplicate_removal_rejects_unknown_comparison_column(client: TestClient):
    headers = _auth(client, "sel_bad_dupes")
    dataset_id = _upload(client, headers, "a,b\n1,x\n1,y\n")

    preview = client.post(
        "/preprocessing/preview",
        headers=headers,
        json={
            "dataset_id": dataset_id,
            "steps": [
                {
                    "operation": "remove_duplicates",
                    "parameters": {"keep": "first", "subset": ["ghost"]},
                }
            ],
        },
    )
    assert preview.status_code == 400, preview.text
    assert "ghost" in preview.text


def test_invalid_column_fails_only_that_step_and_keeps_session_clean(client: TestClient):
    headers = _auth(client, "sel_invalid")
    dataset_id = _upload(client, headers, "a,b\n1,x\n2,y\n")

    result = _apply_batch(
        client,
        headers,
        dataset_id,
        [
            {
                "step_id": "bad-column",
                "operation": "impute_missing",
                "column": "ghost",
                "parameters": {"strategy": "mean"},
            }
        ],
    )
    assert result["applied_count"] == 0
    assert result["failed_count"] == 1
    assert "not found" in (result["operations"][0]["error"] or "").lower()
    assert result["rows_after"] == result["rows_before"]
    assert result["cursor_index"] == -1


def test_invalid_dtype_for_operation_is_reported_per_step(client: TestClient):
    headers = _auth(client, "sel_dtype")
    dataset_id = _upload(client, headers, "text,value\nx,1\ny,2\n")

    result = _apply_batch(
        client,
        headers,
        dataset_id,
        [
            {
                "step_id": "scale-text",
                "operation": "scale",
                "column": ["text"],
                "parameters": {"scaler_type": "standard"},
            }
        ],
    )
    assert result["applied_count"] == 0
    assert result["failed_count"] == 1
    assert "not numeric" in (result["operations"][0]["error"] or "").lower()


def test_automatic_mode_applies_only_selected_issues(client: TestClient):
    headers = _auth(client, "sel_auto")
    dataset_id = _upload(client, headers, "a,b\n1,x\n,y\n1,x\n")

    profile = _profile(client, headers, dataset_id)
    missing_issue = _issue(profile, "missing_values")
    duplicate_issue = _issue(profile, "duplicate_rows")
    assert missing_issue and duplicate_issue, profile["quality_issues"]

    # Select only the missing-value fix. The duplicate issue must remain.
    missing_step = missing_issue["recommended_steps"][0]
    result = _apply_batch(client, headers, dataset_id, [missing_step])
    assert result["applied_count"] >= 1, result

    updated = _profile(client, headers, dataset_id)
    assert _issue(updated, "missing_values") is None, updated["quality_issues"]
    assert _issue(updated, "duplicate_rows") is not None, updated["quality_issues"]

    # Then select only the duplicate fix and confirm it is now applied.
    duplicate_step = duplicate_issue["recommended_steps"][0]
    result = _apply_batch(client, headers, dataset_id, [duplicate_step])
    assert result["applied_count"] == 1, result
    final_profile = _profile(client, headers, dataset_id)
    assert _issue(final_profile, "duplicate_rows") is None, final_profile["quality_issues"]


def test_repeated_automatic_step_id_is_skipped_not_duplicated(client: TestClient):
    headers = _auth(client, "sel_idempotent")
    dataset_id = _upload(
        client,
        headers,
        "value\n1\n2\n3\n4\n5\n6\n7\n8\n9\n100\n",
    )
    step = {
        "step_id": "auto-cap",
        "operation": "handle_outliers",
        "column": ["value"],
        "parameters": {"method": "iqr", "threshold": 1.5, "handling": "cap"},
    }
    first = _apply_batch(client, headers, dataset_id, [step])
    assert first["applied_count"] == 1, first

    second = _apply_batch(client, headers, dataset_id, [step])
    assert second["applied_count"] == 0, second
    assert second["operations"][0]["status"] == "skipped"
    assert second["rows_after"] == first["rows_after"]
    assert second["cols_after"] == first["cols_after"]
    assert second["cursor_index"] == first["cursor_index"]

    session = client.get(f"/preprocessing/sessions/{dataset_id}", headers=headers)
    assert session.status_code == 200
    applied = [op for op in session.json()["operations"] if op["status"] in ("applied", "reapplied")]
    assert len(applied) == 1
