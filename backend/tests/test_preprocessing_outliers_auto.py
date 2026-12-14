"""Tests for automatic-mode outlier detection and issue explanations."""

import io

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from ml_engine.preprocessing.profiling import build_profile


def _upload(client: TestClient, headers: dict, content: str, name: str = "data.csv") -> str:
    response = client.post(
        "/datasets/upload",
        headers=headers,
        files={"file": (name, io.BytesIO(content.encode("utf-8")), "text/csv")},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_profile_detects_outliers_and_recommends_capping():
    csv = "age,score\n10,100\n11,102\n9,98\n1000,999\n12,101\n"
    profile = build_profile(pd.read_csv(io.StringIO(csv)))
    outlier_issues = [issue for issue in profile["quality_issues"] if issue["code"] == "outliers"]
    assert len(outlier_issues) == 1, outlier_issues
    issue = outlier_issues[0]
    assert "age" in issue["columns"] or "score" in issue["columns"], issue["columns"]
    assert issue["severity"] == "warning"
    assert issue["affected_rows"] > 0
    # Outliers are selectable: capping is offered as the recommended (explicit)
    # operation. It is value-changing, so the frontend requires confirmation and
    # does not auto-select it.
    assert len(issue["recommended_steps"]) == 1, issue["recommended_steps"]
    step = issue["recommended_steps"][0]
    assert step["operation"] == "handle_outliers"
    assert step["parameters"]["handling"] == "cap"
    assert set(step["column"]) <= {"age", "score"}


def test_profile_no_outliers_for_clean_data():
    csv = "a,b\n1,2\n2,3\n3,4\n4,5\n"
    profile = build_profile(pd.read_csv(io.StringIO(csv)))
    outlier_issues = [issue for issue in profile["quality_issues"] if issue["code"] == "outliers"]
    assert outlier_issues == [], outlier_issues


def test_outliers_issue_explains_that_capping_needs_review():
    csv = "value\n1\n2\n3\n100\n4\n5\n"
    profile = build_profile(pd.read_csv(io.StringIO(csv)))
    issue = [i for i in profile["quality_issues"] if i["code"] == "outliers"][0]
    # The message should describe why it needs review and mention the available action.
    assert "Review" in issue["recommended_action"]
    assert "cap" in issue["recommended_action"].lower()


def test_automatic_mode_detects_outliers_end_to_end(client: TestClient):
    def auth(username: str):
        email = f"{username}@example.com"
        reg = client.post(
            "/auth/register",
            json={"username": username, "email": email, "password": "strong-pass-123"},
        )
        assert reg.status_code == 201, reg.text
        login = client.post("/auth/login", json={"email": email, "password": "strong-pass-123"})
        assert login.status_code == 200, login.text
        return {"Authorization": f"Bearer {login.json()['access_token']}"}

    headers = auth("auto_outliers")
    csv = "age,score\n10,100\n11,102\n9,98\n1000,999\n12,101\n"
    dataset_id = _upload(client, headers, csv)

    profile_response = client.get(f"/preprocessing/sessions/{dataset_id}/profile", headers=headers)
    assert profile_response.status_code == 200, profile_response.text
    profile = profile_response.json()
    outlier_issues = [i for i in profile["quality_issues"] if i["code"] == "outliers"]
    assert outlier_issues, "expected an outlier issue in automatic mode profile"
    issue = outlier_issues[0]
    assert issue["recommended_steps"], "outlier issues should expose a selectable recommended operation"
    step = issue["recommended_steps"][0]
    assert step["operation"] == "handle_outliers"

    # Applying the recommended capping step updates the working session without
    # changing the row or column count.
    applied = client.post(
        f"/preprocessing/sessions/{dataset_id}/apply-batch",
        headers=headers,
        json={"dataset_id": dataset_id, "steps": [step], "save_version": False},
    )
    assert applied.status_code == 201, applied.text
    body = applied.json()
    assert body["applied_count"] == 1
    assert body["failed_count"] == 0
    assert body["rows_after"] == body["rows_before"]
    assert body["cols_after"] == body["cols_before"]
