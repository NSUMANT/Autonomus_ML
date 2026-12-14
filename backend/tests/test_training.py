from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from app.core.config import settings


def _csv(rows: int = 60) -> str:
    lines = ["age,city,income,target,score"]
    for index in range(rows):
        age = 20 + (index % 40)
        city = "London" if index % 3 == 0 else "Berlin" if index % 3 == 1 else "Paris"
        income = 30000 + index * 750
        target = "yes" if index % 2 == 0 else "no"
        score = 100 + index * 1.5
        lines.append(f"{age},{city},{income},{target},{score}")
    return "\n".join(lines) + "\n"


def _upload(client: TestClient, token: str, name: str = "training.csv") -> str:
    upload = client.post(
        "/datasets/upload",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": (name, _csv(), "text/csv")},
    )
    assert upload.status_code == 201, upload.text
    return upload.json()["id"]


def _create_job(
    client: TestClient,
    token: str,
    dataset_id: str,
    **overrides: Any,
) -> Any:
    payload = {
        "dataset_id": dataset_id,
        "target_column": "target",
        "problem_type": "classification",
        "preprocessing_enabled": True,
        "preprocessing_config": {"impute_missing": True, "remove_duplicates": True},
        "algorithms": ["Logistic Regression", "Decision Tree"],
        "test_size": 0.25,
        "random_state": 7,
    }
    payload.update(overrides)
    return client.post(
        "/training/jobs",
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
    )


def test_training_job_lifecycle_and_model_save(client: TestClient, register_and_login):
    token, _ = register_and_login("trainer", "trainer@example.com")
    dataset_id = _upload(client, token)

    created = _create_job(client, token, dataset_id)
    assert created.status_code == 201, created.text
    job = created.json()
    assert job["status"] in {"pending", "running", "completed"}
    assert job["target_column"] == "target"
    assert len(job["experiments"]) == 2

    detail = client.get(
        f"/training/jobs/{job['id']}", headers={"Authorization": f"Bearer {token}"}
    )
    assert detail.status_code == 200, detail.text
    completed_job = detail.json()
    assert completed_job["status"] == "completed", (
        completed_job["error_message"],
        [experiment["error_message"] for experiment in completed_job["experiments"]],
    )
    assert completed_job["completed_at"] is not None
    assert {experiment["status"] for experiment in completed_job["experiments"]} == {"completed"}

    for experiment in completed_job["experiments"]:
        metrics = experiment["metrics"]
        assert "accuracy" in metrics
        assert "f1" in metrics
        assert metrics["train_rows"] > 0
        assert metrics["test_rows"] > 0

    candidate = completed_job["experiments"][0]
    saved = client.post(
        "/models",
        headers={"Authorization": f"Bearer {token}"},
        json={"experiment_id": candidate["id"], "name": "Candidate One"},
    )
    assert saved.status_code == 201, saved.text
    model = saved.json()
    assert model["name"] == "Candidate One"
    assert len(model["versions"]) == 1
    assert model["versions"][0]["algorithm"] == candidate["algorithm"]
    assert model["versions"][0]["metrics"]["accuracy"] == candidate["metrics"]["accuracy"]

    duplicate = client.post(
        "/models",
        headers={"Authorization": f"Bearer {token}"},
        json={"experiment_id": candidate["id"]},
    )
    assert duplicate.status_code == 409

    listed = client.get("/models", headers={"Authorization": f"Bearer {token}"})
    assert listed.status_code == 200
    assert listed.json()["count"] == 1

    fetched = client.get(
        f"/models/{model['id']}", headers={"Authorization": f"Bearer {token}"}
    )
    assert fetched.status_code == 200
    assert fetched.json()["id"] == model["id"]

    deleted = client.delete(
        f"/models/{model['id']}", headers={"Authorization": f"Bearer {token}"}
    )
    assert deleted.status_code == 204


def test_regression_training(client: TestClient, register_and_login):
    token, _ = register_and_login("regressor", "regressor@example.com")
    dataset_id = _upload(client, token, "regression.csv")

    created = _create_job(
        client,
        token,
        dataset_id,
        target_column="score",
        problem_type="regression",
        algorithms=["Linear Regression", "Decision Tree Regressor"],
        preprocessing_enabled=False,
        preprocessing_config={},
    )
    assert created.status_code == 201, created.text
    job = created.json()

    detail = client.get(
        f"/training/jobs/{job['id']}", headers={"Authorization": f"Bearer {token}"}
    )
    assert detail.status_code == 200
    completed_job = detail.json()
    assert completed_job["status"] == "completed", completed_job
    for experiment in completed_job["experiments"]:
        metrics = experiment["metrics"]
        assert {"mae", "mse", "rmse", "r2"} <= set(metrics)
        assert metrics["test_rows"] > 0


def test_training_uses_saved_preprocessed_version(client: TestClient, register_and_login):
    token, _ = register_and_login("versioned", "versioned@example.com")
    dataset_id = _upload(client, token, "versioned.csv")

    saved_version = client.post(
        "/preprocessing/versions/save",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "dataset_id": dataset_id,
            "steps": [
                {
                    "step_id": "dedupe",
                    "operation": "remove_duplicates",
                    "parameters": {"keep": "first"},
                }
            ],
            "notes": "training version",
        },
    )
    assert saved_version.status_code == 201, saved_version.text
    version_id = saved_version.json()["id"]

    created = _create_job(
        client,
        token,
        dataset_id,
        version_id=version_id,
        algorithms=["Decision Tree"],
    )
    assert created.status_code == 201, created.text
    job = created.json()
    assert job["source_version_id"] == version_id

    detail = client.get(
        f"/training/jobs/{job['id']}", headers={"Authorization": f"Bearer {token}"}
    )
    assert detail.status_code == 200
    assert detail.json()["status"] == "completed", detail.text


def test_training_validation_and_authorization(client: TestClient, register_and_login):
    token, _ = register_and_login("validator", "validator@example.com")
    dataset_id = _upload(client, token, "validation.csv")

    missing_target = _create_job(client, token, dataset_id, target_column="missing")
    assert missing_target.status_code == 422

    bad_algorithm = _create_job(
        client, token, dataset_id, algorithms=["Linear Regression"]
    )
    assert bad_algorithm.status_code == 422

    no_algorithms = _create_job(client, token, dataset_id, algorithms=[])
    assert no_algorithms.status_code == 422

    unauthorized = client.post(
        "/training/jobs",
        json={
            "dataset_id": dataset_id,
            "target_column": "target",
            "problem_type": "classification",
            "algorithms": ["Decision Tree"],
        },
    )
    assert unauthorized.status_code == 401

    assert client.get("/training/jobs").status_code == 401
    assert client.get("/models").status_code == 401

    algorithms = client.get("/training/algorithms")
    assert algorithms.status_code == 200
    assert "Logistic Regression" in algorithms.json()["classification"]
    assert "Linear Regression" in algorithms.json()["regression"]

    artifacts = list((settings.upload_dir / "models").rglob("*.joblib"))
    assert artifacts, "training should persist model artifacts"
