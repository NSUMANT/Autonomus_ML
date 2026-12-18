from __future__ import annotations

from fastapi.testclient import TestClient
import uuid
from app.core import database
from app.models import JobStatus, ProblemType, TrainingJob


def _upload(client: TestClient, token: str, name: str, contents: str) -> str:
    response = client.post("/datasets/upload", headers={"Authorization": f"Bearer {token}"},
                           files={"file": (name, contents, "text/csv")})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _classification_csv(offset: int = 0) -> str:
    rows = ["x,group,target"]
    for index in range(80):
        x = 10 + (index % 20) + offset
        group = "north" if index % 2 == 0 else "south"
        target = "yes" if index % 2 == 0 else "no"
        rows.append(f"{x},{group},{target}")
    return "\n".join(rows) + "\n"


def _train_saved_model(client: TestClient, token: str, dataset_id: str) -> dict:
    headers = {"Authorization": f"Bearer {token}"}
    created = client.post("/training/jobs", headers=headers, json={
        "dataset_id": dataset_id, "target_column": "target", "problem_type": "classification",
        "algorithms": ["Logistic Regression"], "test_size": 0.2, "random_state": 42,
    })
    assert created.status_code == 201, created.text
    job = client.get(f"/training/jobs/{created.json()['id']}", headers=headers).json()
    assert job["status"] == "completed", job
    saved = client.post("/models", headers=headers, json={
        "experiment_id": job["experiments"][0]["id"], "name": "Monitoring model",
    })
    assert saved.status_code == 201, saved.text
    return saved.json()


def test_monitoring_events_notifications_are_persistent_and_user_scoped(client: TestClient, register_and_login):
    token, _ = register_and_login("monitor-owner", "monitor-owner@example.com")
    foreign_token, _ = register_and_login("monitor-other", "monitor-other@example.com")
    dataset_id = _upload(client, token, "monitor.csv", _classification_csv())
    headers = {"Authorization": f"Bearer {token}"}
    jobs = client.get("/training/jobs", headers=headers)
    assert jobs.status_code == 200 and jobs.json()["count"] == 0

    created = client.post("/training/jobs", headers=headers, json={
        "dataset_id": dataset_id, "target_column": "target", "problem_type": "classification",
        "algorithms": ["Logistic Regression"],
    })
    assert created.status_code == 201, created.text
    event_list = client.get("/monitoring/events", headers=headers)
    assert event_list.status_code == 200
    assert {item["event_type"] for item in event_list.json()["items"]} >= {
        "training_queued", "training_started", "training_completed"
    }
    notifications = client.get("/monitoring/notifications?unread_only=true", headers=headers)
    assert notifications.status_code == 200
    terminal = next(item for item in notifications.json()["items"] if item["event_type"] == "training_completed")
    marked = client.patch(f"/monitoring/notifications/{terminal['id']}/read", headers=headers)
    assert marked.status_code == 200 and marked.json()["is_read"] is True
    assert client.get("/monitoring/notifications?unread_only=true", headers=headers).json()["unread_count"] == 1
    assert client.get("/monitoring/events", headers={"Authorization": f"Bearer {foreign_token}"}).json()["count"] == 0
    assert client.patch(f"/monitoring/notifications/{terminal['id']}/read",
                        headers={"Authorization": f"Bearer {foreign_token}"}).status_code == 404
    assert client.delete(f"/monitoring/notifications/{terminal['id']}",
                         headers={"Authorization": f"Bearer {foreign_token}"}).status_code == 404
    assert client.delete(f"/monitoring/notifications/{terminal['id']}", headers=headers).json() == {"cleared": True}
    assert client.get("/monitoring/notifications", headers=headers).json()["count"] == 1


def test_retraining_creates_new_job_and_saves_a_new_version(client: TestClient, register_and_login):
    token, _ = register_and_login("retrain-owner", "retrain-owner@example.com")
    other_token, _ = register_and_login("retrain-other", "retrain-other@example.com")
    dataset_id = _upload(client, token, "retrain.csv", _classification_csv())
    model = _train_saved_model(client, token, dataset_id)
    original_version = model["versions"][0]["id"]
    headers = {"Authorization": f"Bearer {token}"}
    foreign = client.post(f"/training/models/{model['id']}/retrain",
                          headers={"Authorization": f"Bearer {other_token}"},
                          json={"algorithms": ["Decision Tree"]})
    assert foreign.status_code == 404
    invalid_algorithm = client.post(f"/training/models/{model['id']}/retrain", headers=headers,
                                    json={"algorithms": ["Linear Regression"]})
    assert invalid_algorithm.status_code == 422
    created = client.post(f"/training/models/{model['id']}/retrain", headers=headers, json={
        "algorithms": ["Decision Tree"], "test_size": 0.25, "random_state": 11,
    })
    assert created.status_code == 201, created.text
    retraining_job = client.get(f"/training/jobs/{created.json()['id']}", headers=headers).json()
    assert retraining_job["job_type"] == "retraining"
    assert retraining_job["source_model_id"] == model["id"]
    assert retraining_job["status"] == "completed"
    assert retraining_job["progress_percentage"] == 100
    comparison = client.get(f"/training/jobs/{retraining_job['id']}/comparison", headers=headers)
    assert comparison.status_code == 200 and comparison.json()["recommended_candidate_id"]
    candidate_id = retraining_job["experiments"][0]["id"]
    saved = client.post("/models", headers=headers, json={
        "experiment_id": candidate_id, "name": "Monitoring model", "model_id": model["id"],
    })
    assert saved.status_code == 201, saved.text
    versions = client.get(f"/models/{model['id']}/versions", headers=headers).json()["versions"]
    assert [version["version_number"] for version in versions] == [2, 1]
    assert original_version in {version["id"] for version in versions}
    assert versions[0]["experiment_id"] == candidate_id
    notices = client.get("/monitoring/notifications", headers=headers).json()["items"]
    assert any(item["event_type"] == "retraining_completed" and
               "No new model version exists" in item["description"] for item in notices)
    saved_notice = next(item for item in notices if item["event_type"] == "retraining_version_saved")
    assert "v2" in saved_notice["title"]


def test_monitoring_history_clear_is_user_scoped_and_preserves_resources(client: TestClient, register_and_login):
    token, user = register_and_login("clear-owner", "clear-owner@example.com")
    other_token, _ = register_and_login("clear-other", "clear-other@example.com")
    dataset_id = _upload(client, token, "clear.csv", _classification_csv())
    model = _train_saved_model(client, token, dataset_id)
    headers = {"Authorization": f"Bearer {token}"}
    foreign_headers = {"Authorization": f"Bearer {other_token}"}

    # A currently running job must be kept by the atomic terminal-only clear.
    active_id = uuid.uuid4()
    with database.SessionLocal() as db:
        db.add(TrainingJob(id=active_id, user_id=uuid.UUID(user["id"]), dataset_id=uuid.UUID(dataset_id),
                           target_column="target", problem_type=ProblemType.classification,
                           preprocessing_enabled=False, preprocessing_config={}, algorithms=["Decision Tree"],
                           status=JobStatus.running, job_type="initial"))
        db.commit()

    completed = client.get("/monitoring/jobs", headers=headers).json()
    assert any(item["status"] == "completed" for item in completed["items"])
    cleared = client.delete("/monitoring/jobs/history", headers=headers)
    assert cleared.status_code == 200
    assert cleared.json()["cleared_count"] == 1 and cleared.json()["active_count"] == 1
    visible = client.get("/monitoring/jobs", headers=headers).json()["items"]
    assert [item["id"] for item in visible] == [str(active_id)]
    # Pipeline history and the saved model/version remain in the application DB.
    assert client.get("/training/jobs", headers=headers).json()["count"] == 2
    assert client.get(f"/models/{model['id']}/versions", headers=headers).json()["versions"][0]["version_number"] == 1
    assert client.get("/monitoring/jobs", headers=foreign_headers).json()["count"] == 0
    assert client.delete("/monitoring/jobs/history", headers=foreign_headers).json()["cleared_count"] == 0


def test_android_training_history_clear_is_persistent_scoped_and_independent(client: TestClient, register_and_login):
    token, user = register_and_login("android-history-owner", "android-history-owner@example.com")
    other_token, _ = register_and_login("android-history-other", "android-history-other@example.com")
    dataset_id = _upload(client, token, "android-history.csv", _classification_csv())
    headers = {"Authorization": f"Bearer {token}"}
    foreign_headers = {"Authorization": f"Bearer {other_token}"}
    saved_model = _train_saved_model(client, token, dataset_id)

    active_ids = [uuid.uuid4() for _ in range(3)]
    active_statuses = [JobStatus.pending, JobStatus.running, JobStatus.cancelling]
    terminal_ids = [uuid.uuid4() for _ in range(4)]
    terminal_statuses = [JobStatus.completed, JobStatus.partially_completed, JobStatus.failed, JobStatus.cancelled]
    with database.SessionLocal() as db:
        for job_id, status in zip(active_ids + terminal_ids, active_statuses + terminal_statuses):
            db.add(TrainingJob(
                id=job_id, user_id=uuid.UUID(user["id"]), dataset_id=uuid.UUID(dataset_id),
                target_column="target", problem_type=ProblemType.classification,
                preprocessing_enabled=False, preprocessing_config={}, algorithms=["Logistic Regression"],
                status=status, job_type="initial",
            ))
        db.commit()

    before = client.get("/monitoring/jobs/android-history", headers=headers).json()
    notifications_before = client.get("/monitoring/notifications", headers=headers).json()["count"]
    assert before["count"] == 8  # saved run + 3 active + 4 terminal
    cleared = client.delete("/monitoring/jobs/android-history", headers=headers)
    assert cleared.status_code == 200, cleared.text
    response = cleared.json()
    assert response["cleared_count"] == 5  # four synthetic terminal jobs and the saved model's run
    assert response["active_count"] == 3
    assert set(response["cleared_job_ids"]) == {str(item) for item in terminal_ids} | {
        item["id"] for item in before["items"] if item["id"] not in {str(job_id) for job_id in active_ids + terminal_ids}
    }

    android_visible = client.get("/monitoring/jobs/android-history", headers=headers).json()
    assert {item["id"] for item in android_visible["items"]} == {str(item) for item in active_ids}
    # Android-only dismissal does not alter either the web monitoring view or Pipeline history.
    assert client.get("/monitoring/jobs", headers=headers).json()["count"] == 8
    assert client.get("/training/jobs", headers=headers).json()["count"] == 8
    assert client.get("/monitoring/notifications", headers=headers).json()["count"] == notifications_before
    assert client.get("/monitoring/jobs/android-history", headers=foreign_headers).json()["count"] == 0
    assert client.delete("/monitoring/jobs/android-history", headers=foreign_headers).json()["cleared_count"] == 0

    with database.SessionLocal() as db:
        cleared_rows = list(db.query(TrainingJob).filter(TrainingJob.id.in_(terminal_ids + [
            uuid.UUID(item_id) for item_id in response["cleared_job_ids"] if uuid.UUID(item_id) not in terminal_ids
        ])).all())
        assert all(row.android_history_visible is False and row.monitoring_visible is True for row in cleared_rows)
        assert db.query(TrainingJob).filter(TrainingJob.user_id == uuid.UUID(user["id"])).count() == 8

    # The saved model artifact/version and APIs do not depend on Android history visibility.
    model_versions = client.get(f"/models/{saved_model['id']}/versions", headers=headers)
    assert model_versions.status_code == 200 and model_versions.json()["versions"][0]["version_number"] == 1
    schema = client.get(f"/models/{saved_model['id']}/prediction-schema", headers=headers).json()
    row = {feature["name"]: (12 if feature["type"] == "number" else feature["categories"][0]) for feature in schema["features"]}
    prediction = client.post(f"/models/{saved_model['id']}/predict", headers=headers, json={"rows": [row]})
    assert prediction.status_code == 200, prediction.text
    with database.SessionLocal() as db:
        for job_id in active_ids:
            db.get(TrainingJob, job_id).status = JobStatus.cancelled
        db.commit()
    retraining = client.post(f"/training/models/{saved_model['id']}/retrain", headers=headers,
                             json={"algorithms": ["Logistic Regression"]})
    assert retraining.status_code == 201, retraining.text
    after_new_training = client.get("/monitoring/jobs/android-history", headers=headers).json()
    visible_after_new_training = {item["id"] for item in after_new_training["items"]}
    assert retraining.json()["id"] in visible_after_new_training
    assert {str(item) for item in active_ids}.issubset(visible_after_new_training)
    assert not ({str(item) for item in terminal_ids} & visible_after_new_training)


def test_notification_and_activity_clear_are_independent_and_persistent(client: TestClient, register_and_login):
    token, _ = register_and_login("clear-events", "clear-events@example.com")
    dataset_id = _upload(client, token, "clear-events.csv", _classification_csv())
    _train_saved_model(client, token, dataset_id)
    headers = {"Authorization": f"Bearer {token}"}
    event_count = client.get("/monitoring/events", headers=headers).json()["count"]
    notification_count = client.get("/monitoring/notifications", headers=headers).json()["count"]
    assert event_count > 0 and notification_count > 0

    assert client.delete("/monitoring/events/activity", headers=headers).json()["cleared_count"] == event_count
    assert client.get("/monitoring/events", headers=headers).json()["count"] == 0
    # Activity visibility and notification visibility are independently stored.
    assert client.get("/monitoring/notifications", headers=headers).json()["count"] == notification_count
    cleared_notifications = client.delete("/monitoring/notifications", headers=headers)
    assert cleared_notifications.status_code == 200
    assert client.get("/monitoring/notifications", headers=headers).json()["unread_count"] == 0
    assert client.get("/monitoring/notifications", headers=headers).json()["count"] == 0


def test_drift_schema_incompatibility_is_persisted_as_failed_not_no_drift(client: TestClient, register_and_login):
    token, _ = register_and_login("drift-schema", "drift-schema@example.com")
    reference_id = _upload(client, token, "drift-schema-reference.csv", _classification_csv())
    model = _train_saved_model(client, token, reference_id)
    headers = {"Authorization": f"Bearer {token}"}
    incompatible = [
        ("missing.csv", "group,target\nnorth,yes\nsouth,no\n", "missing required training features: x"),
        ("extra.csv", "x,group,target,feature_x\n12,north,yes,1\n13,south,no,2\n", "additional features not used in training: feature_x"),
        ("wrong-type.csv", "x,group,target\n12,10,yes\n13,20,no\n", "feature 'group' has incompatible selected dataset type"),
    ]
    for name, contents, expected in incompatible:
        current_id = _upload(client, token, name, contents)
        response = client.post(f"/monitoring/models/{model['id']}/drift", headers=headers,
                               json={"dataset_id": current_id})
        assert response.status_code == 201, response.text
        report = response.json()
        assert report["status"] == "assessment_failed"
        assert report["result"]["features"] == []
        assert expected in report["result"]["compatibility"]["message"]


def test_drift_assessment_uses_real_dataset_distributions_and_is_owned(client: TestClient, register_and_login):
    token, _ = register_and_login("drift-owner", "drift-owner@example.com")
    other_token, _ = register_and_login("drift-other", "drift-other@example.com")
    reference_id = _upload(client, token, "reference.csv", _classification_csv())
    model = _train_saved_model(client, token, reference_id)
    current_id = _upload(client, token, "shifted.csv", _classification_csv(offset=10000))
    headers = {"Authorization": f"Bearer {token}"}
    identical = client.post(f"/monitoring/models/{model['id']}/drift", headers=headers,
                            json={"dataset_id": reference_id})
    assert identical.status_code == 201, identical.text
    assert identical.json()["status"] == "no_drift"
    response = client.post(f"/monitoring/models/{model['id']}/drift", headers=headers,
                           json={"dataset_id": current_id})
    assert response.status_code == 201, response.text
    report = response.json()
    assert report["status"] == "drift_detected"
    assert report["result"]["reference_rows"] == 80
    assert report["result"]["current_rows"] == 80
    assert any(item["feature"] == "x" and item["drifted"] for item in report["result"]["features"])
    assert report["result"]["model_prediction_drift"]["available"] is True
    listed = client.get("/monitoring/drift-reports", headers=headers)
    assert listed.status_code == 200 and listed.json()["count"] == 2
    assert client.get("/monitoring/drift-reports", headers={"Authorization": f"Bearer {other_token}"}).json()["count"] == 0
    assert client.post(f"/monitoring/models/{model['id']}/drift",
                       headers={"Authorization": f"Bearer {other_token}"},
                       json={"dataset_id": current_id}).status_code == 404
    notification = client.get("/monitoring/notifications", headers=headers).json()
    assert any(item["event_type"] == "drift_detected" for item in notification["items"])


def test_monitoring_auth_and_invalid_drift_inputs(client: TestClient, register_and_login):
    assert client.get("/monitoring/events").status_code == 401
    assert client.get("/monitoring/jobs").status_code == 401
    assert client.delete("/monitoring/jobs/history").status_code == 401
    assert client.delete("/monitoring/notifications").status_code == 401
    assert client.delete("/monitoring/events/activity").status_code == 401
    token, _ = register_and_login("drift-invalid", "drift-invalid@example.com")
    response = client.post("/monitoring/models/00000000-0000-0000-0000-000000000000/drift",
                           headers={"Authorization": f"Bearer {token}"},
                           json={"dataset_id": "00000000-0000-0000-0000-000000000000"})
    assert response.status_code == 404
    bad = client.post("/monitoring/models/00000000-0000-0000-0000-000000000000/drift",
                      headers={"Authorization": f"Bearer {token}"},
                      json={"dataset_id": "00000000-0000-0000-0000-000000000000", "p_value_threshold": 1.2})
    assert bad.status_code == 422


def test_failed_and_cancelled_training_events_are_persisted(client: TestClient, register_and_login, monkeypatch):
    from app.api import training

    token, _ = register_and_login("monitor-lifecycle", "monitor-lifecycle@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    too_small_id = _upload(client, token, "too-small.csv", "x,target\n1,yes\n2,no\n")
    failed = client.post("/training/jobs", headers=headers, json={
        "dataset_id": too_small_id, "target_column": "target", "problem_type": "classification",
        "algorithms": ["Logistic Regression"],
    })
    assert failed.status_code == 201, failed.text
    failed_job = client.get(f"/training/jobs/{failed.json()['id']}", headers=headers).json()
    assert failed_job["status"] == "failed"
    notices = client.get("/monitoring/notifications", headers=headers).json()["items"]
    assert any(item["event_type"] == "training_failed" and failed_job["id"] in item["description"] for item in notices)

    # Hold the runner so the pending job can be explicitly cancelled.
    monkeypatch.setattr(training, "run_training_job", lambda job_id: None)
    cancellable = client.post("/training/jobs", headers=headers, json={
        "dataset_id": too_small_id, "target_column": "target", "problem_type": "classification",
        "algorithms": ["Logistic Regression"],
    })
    assert cancellable.status_code == 201, cancellable.text
    cancelled = client.post(f"/training/jobs/{cancellable.json()['id']}/cancel", headers=headers)
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    notices = client.get("/monitoring/notifications", headers=headers).json()["items"]
    assert any(item["event_type"] == "training_cancelled" and cancellable.json()["id"] in item["description"] for item in notices)
