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
    comparison = client.get(
        f"/training/jobs/{job['id']}/comparison",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert comparison.status_code == 200
    assert comparison.json()["primary_metric"] == "f1"
    assert comparison.json()["recommended_candidate_id"]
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

    prediction = client.post(
        f"/models/{model['id']}/predict",
        headers={"Authorization": f"Bearer {token}"},
        json={"rows": [{"age": 30, "city": "Rome", "income": 50000, "score": 120}]},
    )
    assert prediction.status_code == 200, prediction.text
    assert len(prediction.json()["predictions"]) == 1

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

    created = _create_job(client, token, dataset_id, algorithms=["Decision Tree"])
    assert created.status_code == 201, created.text
    completed = client.get(
        f"/training/jobs/{created.json()['id']}",
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    assert completed["status"] == "completed", completed

    artifacts = list((settings.upload_dir / "models").rglob("*.joblib"))
    assert artifacts, "training should persist model artifacts"


def test_training_cancellation_is_owned_and_pending_job_cancels(client: TestClient, register_and_login):
    token, _ = register_and_login("canceluser", "canceluser@example.com")
    other_token, _ = register_and_login("otheruser", "otheruser@example.com")
    dataset_id = _upload(client, token, "cancel.csv")
    response = _create_job(client, token, dataset_id)
    assert response.status_code == 201
    job_id = response.json()["id"]
    denied = client.post(f"/training/jobs/{job_id}/cancel", headers={"Authorization": f"Bearer {other_token}"})
    assert denied.status_code == 404
    cancelled = client.post(f"/training/jobs/{job_id}/cancel", headers={"Authorization": f"Bearer {token}"})
    # TestClient executes BackgroundTasks before returning, so the job has
    # already reached a terminal state and cancellation must be rejected.
    assert cancelled.status_code == 409


def test_pending_job_cancellation_persists_terminal_candidate_state(client: TestClient, register_and_login, monkeypatch):
    from app.api import training as training_api
    from app.core import database
    from app.models import JobStatus, TrainingJob
    from sqlalchemy import select
    import uuid

    runner = training_api.run_training_job
    monkeypatch.setattr(training_api, "run_training_job", lambda _job_id: None)
    token, _ = register_and_login("pending-cancel", "pending-cancel@example.com")
    dataset_id = _upload(client, token, "pending-cancel.csv")
    created = _create_job(client, token, dataset_id)
    assert created.status_code == 201, created.text
    job_id = created.json()["id"]
    cancelled = client.post(f"/training/jobs/{job_id}/cancel", headers={"Authorization": f"Bearer {token}"})
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["progress_percentage"] == 0
    repeated = client.post(f"/training/jobs/{job_id}/cancel", headers={"Authorization": f"Bearer {token}"})
    assert repeated.status_code == 200
    assert repeated.json()["status"] == "cancelled"
    runner(uuid.UUID(job_id))
    with database.SessionLocal() as db:
        job = db.scalar(select(TrainingJob).where(TrainingJob.id == uuid.UUID(job_id)))
        assert job is not None
        assert job.status == JobStatus.cancelled
        assert job.progress_percentage == 0
        assert all(candidate.status == JobStatus.cancelled for candidate in job.experiments)


def test_active_training_submission_is_rejected_with_structured_job_details(client: TestClient, register_and_login, monkeypatch):
    from app.api import training as training_api

    monkeypatch.setattr(training_api, "run_training_job", lambda _job_id: None)
    token, _ = register_and_login("single-active", "single-active@example.com")
    dataset_id = _upload(client, token, "single-active.csv")
    first = _create_job(client, token, dataset_id, algorithms=["Decision Tree"])
    assert first.status_code == 201, first.text

    second = _create_job(client, token, dataset_id, algorithms=["Logistic Regression"])
    assert second.status_code == 409, second.text
    detail = second.json()["detail"]
    assert detail["active_job_id"] == first.json()["id"]
    assert detail["active_job_status"] == "pending"
    assert detail["active_jobs"] == [{"id": first.json()["id"], "status": "pending"}]

    monitoring = client.get("/training/jobs", headers={"Authorization": f"Bearer {token}"})
    assert [item["id"] for item in monitoring.json()["items"]] == [first.json()["id"]]


def test_running_cancellation_stays_active_and_is_idempotent(client: TestClient, register_and_login, monkeypatch):
    from app.api import training as training_api
    from app.core import database
    from app.models import JobStatus, TrainingJob
    from sqlalchemy import select
    import uuid

    monkeypatch.setattr(training_api, "run_training_job", lambda _job_id: None)
    token, _ = register_and_login("cancelling-state", "cancelling-state@example.com")
    dataset_id = _upload(client, token, "cancelling-state.csv")
    created = _create_job(client, token, dataset_id, algorithms=["Decision Tree"])
    job_id = uuid.UUID(created.json()["id"])
    with database.SessionLocal() as db:
        job = db.scalar(select(TrainingJob).where(TrainingJob.id == job_id))
        job.status = JobStatus.running
        db.commit()

    first_cancel = client.post(f"/training/jobs/{job_id}/cancel", headers={"Authorization": f"Bearer {token}"})
    assert first_cancel.status_code == 200
    assert first_cancel.json()["status"] == "cancelling"
    assert first_cancel.json()["progress_percentage"] == 0

    second_cancel = client.post(f"/training/jobs/{job_id}/cancel", headers={"Authorization": f"Bearer {token}"})
    assert second_cancel.status_code == 200
    assert second_cancel.json()["status"] == "cancelling"

    blocked = _create_job(client, token, dataset_id, algorithms=["Decision Tree"])
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["active_job_status"] == "cancelling"


def test_cancellation_terminates_only_the_owned_worker_process(client: TestClient, register_and_login, monkeypatch):
    import subprocess
    import sys
    import uuid
    from sqlalchemy import select
    from app.api import training as training_api
    from app.core import database
    from app.models import JobStatus, TrainingJob

    monkeypatch.setattr(training_api, "run_training_job", lambda _job_id: None)
    token, _ = register_and_login("worker-cancel", "worker-cancel@example.com")
    dataset_id = _upload(client, token, "worker-cancel.csv")
    created = _create_job(client, token, dataset_id, algorithms=["Decision Tree"])
    job_id = uuid.UUID(created.json()["id"])
    worker = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    unrelated = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    token_id = "unit-worker-identity"
    try:
        with database.SessionLocal() as db:
            job = db.scalar(select(TrainingJob).where(TrainingJob.id == job_id))
            job.status = JobStatus.running
            job.worker_pid = worker.pid
            job.worker_token = token_id
            db.commit()
        processes = dict(training_api._worker_processes)
        processes[job_id] = (worker, token_id)
        monkeypatch.setattr(training_api, "_worker_processes", processes)
        cancelled = client.post(f"/training/jobs/{job_id}/cancel", headers={"Authorization": f"Bearer {token}"})
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["status"] == "cancelled"
        assert worker.poll() is not None
        assert unrelated.poll() is None
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait()
        if unrelated.poll() is None:
            unrelated.terminate()
            unrelated.wait(timeout=3)


def test_worker_recovery_marks_missing_worker_failed_without_restart(client: TestClient, register_and_login, monkeypatch):
    import uuid
    from sqlalchemy import select
    from app.api import training as training_api
    from app.core import database
    from app.models import JobStatus, TrainingJob

    monkeypatch.setattr(training_api, "run_training_job", lambda _job_id: None)
    token, _ = register_and_login("worker-recovery", "worker-recovery@example.com")
    dataset_id = _upload(client, token, "worker-recovery.csv")
    created = _create_job(client, token, dataset_id, algorithms=["Decision Tree"])
    job_id = uuid.UUID(created.json()["id"])
    with database.SessionLocal() as db:
        job = db.scalar(select(TrainingJob).where(TrainingJob.id == job_id))
        job.status = JobStatus.running
        job.worker_pid = 2**30
        job.worker_token = "previous-process-instance"
        db.commit()

    training_api.recover_training_workers()

    detail = client.get(f"/training/jobs/{job_id}", headers={"Authorization": f"Bearer {token}"}).json()
    assert detail["status"] == "failed"
    assert "was not running after backend recovery" in detail["error_message"]
    assert detail["experiments"][0]["status"] == "failed"


def test_svm_classification_and_regression_train_save_and_predict(client: TestClient, register_and_login):
    token, _ = register_and_login("svmuser", "svmuser@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    dataset_id = _upload(client, token, "svm.csv")
    for problem, target, algorithm in [
        ("classification", "target", "Support Vector Machine"),
        ("regression", "score", "Support Vector Regressor"),
    ]:
        response = _create_job(
            client, token, dataset_id, target_column=target,
            problem_type=problem, algorithms=[algorithm],
            preprocessing_enabled=True, preprocessing_config={"impute_missing": True},
        )
        assert response.status_code == 201, response.text
        job = client.get(f"/training/jobs/{response.json()['id']}", headers=headers).json()
        assert job["status"] == "completed", job
        candidate = job["experiments"][0]
        assert candidate["algorithm"] == algorithm
        assert candidate["status"] == "completed", candidate
        assert candidate["metrics"]
        saved = client.post("/models", headers=headers, json={"experiment_id": candidate["id"], "name": algorithm})
        assert saved.status_code == 201, saved.text
        features = {"age": 35, "city": "unseen city", "income": 55000, "target": "yes", "score": 125.0}
        features.pop(target, None)
        schema = client.get(f"/models/{saved.json()['id']}/prediction-schema", headers=headers)
        assert schema.status_code == 200, schema.text
        expected_features = ["age", "city", "income", "score"] if target == "target" else ["age", "city", "income", "target"]
        assert [feature["name"] for feature in schema.json()["features"]] == expected_features
        prediction = client.post(f"/models/{saved.json()['id']}/predict", headers=headers, json={"rows": [features]})
        assert prediction.status_code == 200, prediction.text
        assert len(prediction.json()["predictions"]) == 1
        if problem == "classification":
            assert prediction.json()["probabilities"]
        else:
            assert isinstance(prediction.json()["predictions"][0], (int, float))
            assert prediction.json()["probabilities"] is None
        invalid_numeric = dict(features)
        numeric_name = "age"
        invalid_numeric[numeric_name] = "not-a-number"
        invalid = client.post(f"/models/{saved.json()['id']}/predict", headers=headers, json={"rows": [invalid_numeric]})
        assert invalid.status_code == 422
        missing = client.post(f"/models/{saved.json()['id']}/predict", headers=headers, json={"rows": [{}]})
        assert missing.status_code == 422


def test_prediction_schema_and_prediction_can_target_an_exact_saved_version(client: TestClient, register_and_login):
    token, _ = register_and_login("versioned-predict", "versioned-predict@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    dataset_id = _upload(client, token, "versioned.csv")
    first_job = _create_job(client, token, dataset_id, algorithms=["Logistic Regression"])
    assert first_job.status_code == 201, first_job.text
    first_detail = client.get(f"/training/jobs/{first_job.json()['id']}", headers=headers).json()
    assert first_detail["status"] == "completed", first_detail
    first_save = client.post("/models", headers=headers, json={
        "experiment_id": first_detail["experiments"][0]["id"], "name": "Versioned model",
    })
    assert first_save.status_code == 201, first_save.text
    model_id = first_save.json()["id"]
    v1_id = first_save.json()["versions"][0]["id"]

    retraining = client.post(f"/training/models/{model_id}/retrain", headers=headers,
                             json={"algorithms": ["Logistic Regression"]})
    assert retraining.status_code == 201, retraining.text
    retrain_detail = client.get(f"/training/jobs/{retraining.json()['id']}", headers=headers).json()
    assert retrain_detail["status"] == "completed", retrain_detail
    second_save = client.post("/models", headers=headers, json={
        "experiment_id": retrain_detail["experiments"][0]["id"],
        "name": "Versioned model", "model_id": model_id,
    })
    assert second_save.status_code == 201, second_save.text
    versions = second_save.json()["versions"]
    assert [item["version_number"] for item in versions] == [2, 1]
    v2_id = versions[0]["id"]

    latest_schema = client.get(f"/models/{model_id}/prediction-schema", headers=headers)
    old_schema = client.get(f"/models/{model_id}/prediction-schema?version_id={v1_id}", headers=headers)
    assert latest_schema.status_code == 200 and latest_schema.json()["version_id"] == v2_id
    assert latest_schema.json()["version"] == 2
    assert old_schema.status_code == 200 and old_schema.json()["version_id"] == v1_id
    assert old_schema.json()["version"] == 1
    row = {feature["name"]: (12 if feature["type"] == "number" else feature["categories"][0])
           for feature in old_schema.json()["features"]}
    prediction = client.post(f"/models/{model_id}/predict", headers=headers,
                             json={"rows": [row], "version_id": v1_id})
    assert prediction.status_code == 200, prediction.text
    assert prediction.json()["version"] == 1
    assert prediction.json()["version_id"] == v1_id
    assert client.get(f"/models/{model_id}/prediction-schema?version_id=00000000-0000-0000-0000-000000000000",
                      headers=headers).status_code == 404


def test_candidate_failure_does_not_stop_later_candidates(client: TestClient, register_and_login, monkeypatch):
    from app.api import training as training_api

    original_train = training_api.train_candidate

    def fail_decision_tree(*args, **kwargs):
        if kwargs["algorithm"] == "Decision Tree":
            raise RuntimeError("intentional candidate-level failure")
        return original_train(*args, **kwargs)

    monkeypatch.setattr(training_api, "train_candidate", fail_decision_tree)
    monkeypatch.setattr(training_api, "start_run", lambda **kwargs: (_ for _ in ()).throw(RuntimeError("tracking unavailable")))
    token, _ = register_and_login("partial-run", "partial-run@example.com")
    dataset_id = _upload(client, token, "partial.csv")
    response = _create_job(
        client, token, dataset_id,
        algorithms=["Decision Tree", "Logistic Regression"],
    )
    assert response.status_code == 201, response.text
    job = client.get(f"/training/jobs/{response.json()['id']}", headers={"Authorization": f"Bearer {token}"}).json()
    assert job["status"] == "partially_completed"
    assert job["progress_percentage"] == 100
    failed, successful = job["experiments"]
    assert failed["status"] == "failed"
    assert failed["metrics"] == {}
    assert "intentional candidate-level failure" in failed["error_message"]
    assert failed["execution_seconds"] is not None
    assert successful["status"] == "completed"
    assert successful["metrics"]["accuracy"] >= 0
    assert successful["model_artifact_path"]
    assert "MLflow run creation failed" in " ".join(log["message"] for log in job["execution_logs"])


def test_all_candidate_failures_finish_job_at_100_percent(client: TestClient, register_and_login, monkeypatch):
    from app.api import training as training_api

    monkeypatch.setattr(training_api, "train_candidate", lambda *args, **kwargs: (_ for _ in ()).throw(ValueError("bad candidate input")))
    monkeypatch.setattr(training_api, "start_run", lambda **kwargs: (None, None, None))
    token, _ = register_and_login("all-failed", "all-failed@example.com")
    dataset_id = _upload(client, token, "all-failed.csv")
    response = _create_job(client, token, dataset_id, algorithms=["Decision Tree", "Logistic Regression"])
    assert response.status_code == 201, response.text
    job = client.get(f"/training/jobs/{response.json()['id']}", headers={"Authorization": f"Bearer {token}"}).json()
    assert job["status"] == "failed"
    assert job["progress_percentage"] == 100
    assert len(job["experiments"]) == 2
    assert all(item["status"] == "failed" and item["metrics"] == {} for item in job["experiments"])


def test_job_level_data_failure_does_not_claim_candidates_were_attempted(client: TestClient, register_and_login, monkeypatch):
    from app.api import training as training_api

    monkeypatch.setattr(training_api, "_load_job_frame", lambda *args: (_ for _ in ()).throw(RuntimeError("dataset storage unavailable")))
    token, _ = register_and_login("fatal-prepare", "fatal-prepare@example.com")
    dataset_id = _upload(client, token, "fatal-prepare.csv")
    response = _create_job(client, token, dataset_id, algorithms=["Decision Tree", "Logistic Regression"])
    assert response.status_code == 201, response.text
    job = client.get(f"/training/jobs/{response.json()['id']}", headers={"Authorization": f"Bearer {token}"}).json()
    assert job["status"] == "failed"
    assert job["progress_percentage"] == 0
    assert "dataset storage unavailable" in job["error_message"]
    assert all(candidate["status"] == "failed" and candidate["metrics"] == {} for candidate in job["experiments"])
    assert all(candidate["execution_seconds"] is None for candidate in job["experiments"])


def test_mlflow_unavailable_does_not_break_training_and_runs_are_owned(client: TestClient, register_and_login, monkeypatch):
    from app.core.config import settings
    monkeypatch.setattr(settings, "mlflow_tracking_uri", "http://127.0.0.1:1")
    token, _ = register_and_login("mlflowdown", "mlflowdown@example.com")
    other, _ = register_and_login("mlflowother", "mlflowother@example.com")
    dataset_id = _upload(client, token, "mlflow-down.csv")
    response = _create_job(client, token, dataset_id, algorithms=["Decision Tree"])
    assert response.status_code == 201
    headers = {"Authorization": f"Bearer {token}"}
    job = client.get(f"/training/jobs/{response.json()['id']}", headers=headers).json()
    assert job["status"] == "completed"
    assert any("MLflow run creation failed" in entry["message"] for entry in job["execution_logs"])
    runs = client.get(f"/training/jobs/{job['id']}/mlflow", headers=headers)
    assert runs.status_code == 200
    assert runs.json()["runs"][0]["available"] is False
    candidate_id = job["experiments"][0]["id"]
    forbidden = client.get(f"/training/candidates/{candidate_id}/mlflow", headers={"Authorization": f"Bearer {other}"})
    assert forbidden.status_code == 404


def test_all_classification_algorithms_complete_and_xgboost_json_is_strict(client: TestClient, register_and_login):
    from ml_engine.training.engine import algorithms_for

    token, _ = register_and_login("iris-five", "iris-five@example.com")
    dataset_id = _upload(client, token, "iris-five.csv")
    created = _create_job(client, token, dataset_id, algorithms=algorithms_for("classification"))
    assert created.status_code == 201, created.text
    job = client.get(f"/training/jobs/{created.json()['id']}", headers={"Authorization": f"Bearer {token}"}).json()
    assert job["status"] == "completed", job["error_message"]
    assert job["progress_percentage"] == 100
    assert all(candidate["status"] == "completed" for candidate in job["experiments"])
    xgb = next(candidate for candidate in job["experiments"] if candidate["algorithm"] == "XGBoost")
    assert xgb["parameters"]["estimator_parameters"]["missing"] is None
    assert xgb["metrics"]["accuracy"] is not None
    assert xgb["model_artifact_path"]
    assert xgb["completed_at"] and xgb["execution_seconds"] is not None
    logs = job["execution_logs"]
    assert any(entry.get("stage") == "fit" for entry in logs)
    assert any(entry.get("stage") == "database_persistence_completed" for entry in logs)


def test_xgboost_candidate_persistence_failure_recovers_and_continues(client: TestClient, register_and_login):
    from sqlalchemy import event
    from app.core import database
    from app.models import Experiment

    session_class = database.SessionLocal.class_
    fired = {"value": False}

    def fail_once(_session, _flush_context, _instances):
        if fired["value"]:
            return
        if any(isinstance(item, Experiment) and item.algorithm == "XGBoost" and item.status == "completed"
               for item in _session.new | _session.dirty):
            fired["value"] = True
            raise RuntimeError("injected PostgreSQL candidate persistence failure")

    event.listen(session_class, "before_flush", fail_once)
    try:
        token, _ = register_and_login("persist-recovery", "persist-recovery@example.com")
        dataset_id = _upload(client, token, "persist-recovery.csv")
        created = _create_job(client, token, dataset_id, algorithms=["XGBoost", "Decision Tree"])
        assert created.status_code == 201, created.text
        job = client.get(f"/training/jobs/{created.json()['id']}", headers={"Authorization": f"Bearer {token}"}).json()
    finally:
        event.remove(session_class, "before_flush", fail_once)
    assert fired["value"]
    assert job["status"] == "partially_completed", job
    assert job["progress_percentage"] == 100
    by_name = {candidate["algorithm"]: candidate for candidate in job["experiments"]}
    assert by_name["XGBoost"]["status"] == "failed"
    assert "injected PostgreSQL candidate persistence failure" in by_name["XGBoost"]["error_message"]
    assert by_name["Decision Tree"]["status"] == "completed"
    assert by_name["Decision Tree"]["metrics"]
    assert all(candidate["status"] != "pending" for candidate in job["experiments"])


def test_all_regression_algorithms_complete(client: TestClient, register_and_login):
    from ml_engine.training.engine import algorithms_for

    token, _ = register_and_login("reg-five", "reg-five@example.com")
    dataset_id = _upload(client, token, "reg-five.csv")
    created = _create_job(
        client, token, dataset_id, target_column="score", problem_type="regression",
        algorithms=algorithms_for("regression"),
    )
    assert created.status_code == 201, created.text
    job = client.get(f"/training/jobs/{created.json()['id']}", headers={"Authorization": f"Bearer {token}"}).json()
    assert job["status"] == "completed", job["error_message"]
    assert job["progress_percentage"] == 100
    assert all(candidate["status"] == "completed" for candidate in job["experiments"])
    assert all({"mae", "mse", "rmse", "r2"} <= candidate["metrics"].keys() for candidate in job["experiments"])


def test_cancellation_between_candidates_keeps_attempt_progress(client: TestClient, register_and_login, monkeypatch):
    from app.api import training as training_api
    from app.core import database
    from app.models import TrainingJob
    from sqlalchemy import select
    import uuid

    original = training_api.train_candidate
    calls = {"count": 0}

    def cancel_after_first(*args, **kwargs):
        result = original(*args, **kwargs)
        calls["count"] += 1
        if calls["count"] == 1:
            with database.SessionLocal() as other_db:
                job = other_db.scalar(select(TrainingJob).order_by(TrainingJob.created_at.desc()))
                job.cancellation_requested = True
                other_db.commit()
        return result

    monkeypatch.setattr(training_api, "train_candidate", cancel_after_first)
    monkeypatch.setattr(training_api, "start_run", lambda **kwargs: (None, None, None))
    token, _ = register_and_login("cancel-between", "cancel-between@example.com")
    dataset_id = _upload(client, token, "cancel-between.csv")
    created = _create_job(client, token, dataset_id, algorithms=["Decision Tree", "Logistic Regression"])
    job = client.get(f"/training/jobs/{created.json()['id']}", headers={"Authorization": f"Bearer {token}"}).json()
    assert calls["count"] == 1
    assert job["status"] == "cancelled"
    assert job["progress_percentage"] == 50
    statuses = {candidate["status"] for candidate in job["experiments"]}
    assert statuses == {"completed", "cancelled"}
    assert all(candidate["status"] != "pending" for candidate in job["experiments"])


def _upload_csv_text(client: TestClient, token: str, filename: str, contents: str) -> str:
    response = client.post(
        "/datasets/upload",
        headers={"Authorization": f"Bearer {token}"},
        files={"file": (filename, contents, "text/csv")},
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_iris_original_labels_survive_model_save_reload_and_probability_mapping(client: TestClient, register_and_login):
    from sklearn.datasets import load_iris

    token, _ = register_and_login("iris-labels", "iris-labels@example.com")
    iris = load_iris(as_frame=True)
    frame = iris.data.copy()
    frame["species"] = [["Setosa", "Versicolor", "Virginica"][index] for index in iris.target]
    dataset_id = _upload_csv_text(client, token, "iris-labels.csv", frame.to_csv(index=False))
    created = _create_job(client, token, dataset_id, target_column="species", algorithms=["Decision Tree"])
    assert created.status_code == 201, created.text
    headers = {"Authorization": f"Bearer {token}"}
    job = client.get(f"/training/jobs/{created.json()['id']}", headers=headers).json()
    candidate = job["experiments"][0]
    assert candidate["status"] == "completed", candidate
    saved = client.post("/models", headers=headers, json={"experiment_id": candidate["id"], "name": "Iris species"})
    assert saved.status_code == 201, saved.text
    model = saved.json()
    persisted_labels = model["versions"][0]["training_parameters"]["class_labels"]
    assert persisted_labels == ["Setosa", "Versicolor", "Virginica"]

    row = frame.iloc[-1].drop("species").to_dict()
    request = {"rows": [row]}
    first = client.post(f"/models/{model['id']}/predict", headers=headers, json=request)
    again = client.post(f"/models/{model['id']}/predict", headers=headers, json=request)
    assert first.status_code == 200, first.text
    assert first.json()["predictions"] == ["Virginica"]
    assert first.json()["predicted_label"] == "Virginica"
    assert first.json()["predicted_encoded_value"] == 2
    assert first.json()["prediction_metadata"]["class_labels_available"] is True
    assert first.json()["predictions"] == again.json()["predictions"]
    probabilities = first.json()["probabilities"][0]
    assert set(probabilities) == set(persisted_labels)
    assert list(probabilities) == persisted_labels
    assert [item["class_label"] for item in first.json()["probability_pairs"][0]] == persisted_labels
    assert probabilities["Virginica"] == max(probabilities.values())

    out_of_range = dict(row)
    out_of_range["sepal length (cm)"] = 100.0
    warned = client.post(f"/models/{model['id']}/predict", headers=headers, json={"rows": [out_of_range]})
    assert warned.status_code == 200, warned.text
    assert any(item["feature"] == "sepal length (cm)" for item in warned.json()["warnings"])


def test_numeric_original_target_labels_are_decoded_not_replaced_by_indexes(client: TestClient, register_and_login):
    token, _ = register_and_login("numeric-labels", "numeric-labels@example.com")
    rows = ["amount,category,target"]
    for index in range(40):
        rows.append(f"{index},{'a' if index % 2 == 0 else 'b'},{10 if index % 2 == 0 else 30}")
    dataset_id = _upload_csv_text(client, token, "numeric-labels.csv", "\n".join(rows) + "\n")
    created = _create_job(client, token, dataset_id, algorithms=["Logistic Regression"])
    headers = {"Authorization": f"Bearer {token}"}
    job = client.get(f"/training/jobs/{created.json()['id']}", headers=headers).json()
    candidate = job["experiments"][0]
    saved = client.post("/models", headers=headers, json={"experiment_id": candidate["id"], "name": "Numeric labels"}).json()
    prediction = client.post(
        f"/models/{saved['id']}/predict", headers=headers,
        json={"rows": [{"amount": 8, "category": "a"}]},
    )
    assert prediction.status_code == 200, prediction.text
    assert prediction.json()["predictions"] == [10]
    assert prediction.json()["predicted_label"] == 10
    assert set(prediction.json()["probabilities"][0]) == {"10", "30"}


def test_missing_legacy_class_metadata_is_recovered_from_exact_source(client: TestClient, register_and_login):
    import uuid
    import joblib
    from app.core import database
    from app.models import Model

    token, _ = register_and_login("missing-labels", "missing-labels@example.com")
    dataset_id = _upload(client, token, "missing-labels.csv")
    created = _create_job(client, token, dataset_id, algorithms=["Decision Tree"])
    headers = {"Authorization": f"Bearer {token}"}
    job = client.get(f"/training/jobs/{created.json()['id']}", headers=headers).json()
    saved = client.post("/models", headers=headers, json={"experiment_id": job["experiments"][0]["id"], "name": "No label metadata"}).json()
    with database.SessionLocal() as db:
        model = db.get(Model, uuid.UUID(saved["id"]))
        version = model.versions[0]
        version.training_parameters = {key: value for key, value in version.training_parameters.items() if key != "class_labels"}
        pipeline = joblib.load(version.model_artifact_path)
        del pipeline._target_classes
        joblib.dump(pipeline, version.model_artifact_path)
        db.commit()
    prediction = client.post(
        f"/models/{saved['id']}/predict", headers=headers,
        json={"rows": [{"age": 28, "city": "London", "income": 36000, "score": 120.0}]},
    )
    assert prediction.status_code == 200, prediction.text
    assert prediction.json()["predicted_label"] in {"no", "yes"}
    assert prediction.json()["prediction_metadata"]["class_labels_available"] is True
    assert set(prediction.json()["probabilities"][0]) == {"no", "yes"}
    with database.SessionLocal() as db:
        model = db.get(Model, uuid.UUID(saved["id"]))
        assert model.versions[0].training_parameters["class_labels"] == ["no", "yes"]


def test_unrecoverable_legacy_mapping_uses_unlabeled_estimator_values_safely(client: TestClient, register_and_login):
    import uuid
    import joblib
    from app.core import database
    from app.models import Model, TrainingJob

    token, _ = register_and_login("unavailable-labels", "unavailable-labels@example.com")
    dataset_id = _upload(client, token, "unavailable-labels.csv")
    created = _create_job(client, token, dataset_id, algorithms=["Decision Tree"])
    headers = {"Authorization": f"Bearer {token}"}
    job = client.get(f"/training/jobs/{created.json()['id']}", headers=headers).json()
    saved = client.post("/models", headers=headers,
                       json={"experiment_id": job["experiments"][0]["id"], "name": "Unrecoverable labels"}).json()
    with database.SessionLocal() as db:
        model = db.get(Model, uuid.UUID(saved["id"]))
        version = model.versions[0]
        version.training_parameters = {key: value for key, value in version.training_parameters.items() if key != "class_labels"}
        pipeline = joblib.load(version.model_artifact_path)
        del pipeline._target_classes
        joblib.dump(pipeline, version.model_artifact_path)
        training_job = db.get(TrainingJob, version.experiment.job_id)
        training_job.target_column = "missing-source-column"
        db.commit()
    prediction = client.post(f"/models/{saved['id']}/predict", headers=headers,
                             json={"rows": [{"age": 28, "city": "London", "income": 36000, "score": 120.0}]})
    assert prediction.status_code == 200, prediction.text
    assert prediction.json()["prediction_metadata"]["class_labels_available"] is False
    assert prediction.json()["prediction_metadata"]["class_labels"] is None
    assert prediction.json()["predicted_label"] in (0, 1)
    assert list(prediction.json()["probabilities"][0]) == ["0", "1"]


def test_prediction_contract_keeps_regression_numeric(client: TestClient, register_and_login):
    token, _ = register_and_login("numeric-prediction", "numeric-prediction@example.com")
    dataset_id = _upload(client, token, "numeric-prediction.csv")
    created = _create_job(client, token, dataset_id, target_column="score", problem_type="regression",
                          algorithms=["Linear Regression"], preprocessing_enabled=False,
                          preprocessing_config={})
    assert created.status_code == 201, created.text
    headers = {"Authorization": f"Bearer {token}"}
    job = client.get(f"/training/jobs/{created.json()['id']}", headers=headers).json()
    saved = client.post("/models", headers=headers,
                        json={"experiment_id": job["experiments"][0]["id"], "name": "Regression"}).json()
    prediction = client.post(f"/models/{saved['id']}/predict", headers=headers,
                             json={"rows": [{"age": 28, "city": "London", "income": 36000, "target": "yes"}]})
    assert prediction.status_code == 200, prediction.text
    assert isinstance(prediction.json()["predictions"][0], (int, float))
    assert prediction.json()["predicted_label"] is None
    assert prediction.json()["predicted_encoded_value"] is None
