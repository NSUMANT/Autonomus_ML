from __future__ import annotations

from fastapi.testclient import TestClient
import uuid
from pathlib import Path
from app.core import database
from app.models import Experiment, JobStatus, Model, ModelVersion, ProblemType, TrainingJob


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
        "algorithms": ["Logistic Regression"], "test_size": 0.25, "random_state": 11,
        "preprocessing_mode": "configure", "preprocessing_enabled": True,
        "preprocessing_config": {"impute_missing": True, "remove_duplicates": True},
    })
    assert created.status_code == 201, created.text
    retraining_job = client.get(f"/training/jobs/{created.json()['id']}", headers=headers).json()
    assert retraining_job["job_type"] == "retraining"
    assert retraining_job["source_model_id"] == model["id"]
    assert retraining_job["status"] == "completed"
    assert retraining_job["algorithms"] == ["Logistic Regression"]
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
    assert versions[0]["model_artifact_path"] != model["versions"][0]["model_artifact_path"]
    assert versions[0]["training_parameters"]["preprocessing_config"] != model["versions"][0]["training_parameters"]["preprocessing_config"]
    assert versions[0]["training_parameters"]["dataset_id"] == dataset_id
    assert versions[0]["training_parameters"]["source_model_version_id"] == original_version
    notices = client.get("/monitoring/notifications", headers=headers).json()["items"]
    assert any(item["event_type"] == "retraining_completed" and
               "No new model version exists" in item["description"] for item in notices)
    saved_notice = next(item for item in notices if item["event_type"] == "retraining_version_saved")
    assert "v2" in saved_notice["title"]

    v2_id = versions[0]["id"]
    retrain_v2 = client.post(f"/training/models/{model['id']}/retrain", headers=headers, json={
        "algorithms": ["Logistic Regression"], "dataset_id": dataset_id,
    })
    assert retrain_v2.status_code == 201, retrain_v2.text
    v3_job = client.get(f"/training/jobs/{retrain_v2.json()['id']}", headers=headers).json()
    assert v3_job["status"] == "completed", v3_job
    saved_v3 = client.post("/models", headers=headers, json={
        "experiment_id": v3_job["experiments"][0]["id"], "model_id": model["id"],
    })
    assert saved_v3.status_code == 201, saved_v3.text
    v3_versions = saved_v3.json()["versions"]
    assert [item["version_number"] for item in v3_versions] == [3, 2, 1]
    assert saved_v3.json()["id"] == model["id"]
    assert v3_versions[1]["id"] == v2_id
    assert v3_versions[2]["id"] == original_version
    assert v3_versions[2]["metrics"] == model["versions"][0]["metrics"]
    assert v3_versions[2]["training_parameters"] == model["versions"][0]["training_parameters"]
    assert v3_versions[0]["training_parameters"]["source_model_version_id"] == v2_id

    for saved_version in v3_versions[1:]:
        schema = client.get(
            f"/models/{model['id']}/prediction-schema?version_id={saved_version['id']}", headers=headers
        )
        assert schema.status_code == 200, schema.text
        row = {
            feature["name"]: (
                12 if feature["type"] == "number" else feature["categories"][0]
                if feature["categories"] else "north"
            )
            for feature in schema.json()["features"]
        }
        prediction = client.post(f"/models/{model['id']}/predict", headers=headers,
                                 json={"rows": [row], "version_id": saved_version["id"]})
        assert prediction.status_code == 200, prediction.text
        assert prediction.json()["version_id"] == saved_version["id"]


def test_legacy_retraining_metadata_is_recovered_from_owned_version_and_job(client: TestClient, register_and_login):
    token, _ = register_and_login("retrain-legacy", "retrain-legacy@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    dataset_id = _upload(client, token, "legacy.csv", _classification_csv())
    model = _train_saved_model(client, token, dataset_id)
    other_model = _train_saved_model(client, token, dataset_id)
    version = model["versions"][0]

    with database.SessionLocal() as db:
        stored_model = db.get(Model, uuid.UUID(model["id"]))
        stored_version = next(item for item in stored_model.versions if str(item.id) == version["id"])
        stored_version.training_parameters = {
            key: value for key, value in stored_version.training_parameters.items()
            if key not in {"dataset_id", "dataset_name", "feature_columns"}
        }
        source_job = db.get(TrainingJob, stored_version.experiment.job_id)
        # This is the legacy lineage defect: old saves could attach a retraining
        # candidate to a different model identity without validating source_model_id.
        source_job.source_model_id = uuid.UUID(other_model["id"])
        db.commit()

    models_response = client.get("/models", headers=headers)
    assert models_response.status_code == 200, models_response.text
    recovered = next(item for item in models_response.json()["items"] if item["id"] == model["id"])
    recovered_version = recovered["versions"][0]
    assert recovered_version["training_parameters"]["dataset_id"] == dataset_id
    assert recovered_version["training_parameters"]["dataset_name"] == "legacy.csv"
    assert recovered_version["training_parameters"]["feature_columns"] == ["x", "group"]

    compatibility = client.get(
        f"/training/models/{model['id']}/retrain/compatibility", headers=headers,
        params={"dataset_id": dataset_id},
    )
    assert compatibility.status_code == 200, compatibility.text
    assert any("legacy job points to a different owned model" in warning
               for warning in compatibility.json()["warnings"])
    retraining = client.post(f"/training/models/{model['id']}/retrain", headers=headers, json={
        "algorithms": ["Logistic Regression"], "dataset_id": dataset_id,
    })
    assert retraining.status_code == 201, retraining.text
    retrained_job = client.get(f"/training/jobs/{retraining.json()['id']}", headers=headers).json()
    saved = client.post("/models", headers=headers, json={
        "experiment_id": retrained_job["experiments"][0]["id"], "model_id": model["id"],
    })
    assert saved.status_code == 201, saved.text
    assert saved.json()["id"] == model["id"]
    assert [item["version_number"] for item in saved.json()["versions"]] == [2, 1]


def test_failed_candidate_save_rolls_back_and_can_be_retried_once(client: TestClient, register_and_login, monkeypatch):
    from sqlalchemy.exc import IntegrityError
    from app.api import models as models_api

    token, _ = register_and_login("version-save-retry", "version-save-retry@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    dataset_id = _upload(client, token, "version-save-retry.csv", _classification_csv())
    model = _train_saved_model(client, token, dataset_id)
    created = client.post(f"/training/models/{model['id']}/retrain", headers=headers, json={
        "algorithms": ["Logistic Regression"], "dataset_id": dataset_id,
    })
    job = client.get(f"/training/jobs/{created.json()['id']}", headers=headers).json()
    candidate_id = job["experiments"][0]["id"]
    original_add_event = models_api.add_event

    def fail_after_version_flush(db, **kwargs):
        if kwargs.get("event_type") == "retraining_version_saved":
            raise IntegrityError("injected version event failure", {}, RuntimeError("test"))
        return original_add_event(db, **kwargs)

    monkeypatch.setattr(models_api, "add_event", fail_after_version_flush)
    failed = client.post("/models", headers=headers, json={"experiment_id": candidate_id, "model_id": model["id"]})
    assert failed.status_code == 409, failed.text
    after_rollback = client.get(f"/models/{model['id']}/versions", headers=headers).json()
    assert [item["version_number"] for item in after_rollback["versions"]] == [1]

    monkeypatch.setattr(models_api, "add_event", original_add_event)
    retried = client.post("/models", headers=headers, json={"experiment_id": candidate_id, "model_id": model["id"]})
    assert retried.status_code == 201, retried.text
    assert retried.json()["id"] == model["id"]
    assert [item["version_number"] for item in retried.json()["versions"]] == [2, 1]
    duplicate = client.post("/models", headers=headers, json={"experiment_id": candidate_id, "model_id": model["id"]})
    assert duplicate.status_code == 409
    assert [item["version_number"] for item in client.get(f"/models/{model['id']}/versions", headers=headers).json()["versions"]] == [2, 1]


def test_failed_or_cancelled_retraining_candidates_never_create_versions(client: TestClient, register_and_login):
    token, _ = register_and_login("version-save-terminal", "version-save-terminal@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    dataset_id = _upload(client, token, "version-save-terminal.csv", _classification_csv())
    model = _train_saved_model(client, token, dataset_id)
    for terminal_status in (JobStatus.failed, JobStatus.cancelled):
        created = client.post(f"/training/models/{model['id']}/retrain", headers=headers, json={
            "algorithms": ["Logistic Regression"], "dataset_id": dataset_id,
        })
        assert created.status_code == 201, created.text
        job = client.get(f"/training/jobs/{created.json()['id']}", headers=headers).json()
        with database.SessionLocal() as db:
            experiment = db.get(Experiment, uuid.UUID(job["experiments"][0]["id"]))
            experiment.status = terminal_status
            db.commit()
        rejected = client.post("/models", headers=headers, json={
            "experiment_id": job["experiments"][0]["id"], "model_id": model["id"],
        })
        assert rejected.status_code == 409
        assert [item["version_number"] for item in client.get(
            f"/models/{model['id']}/versions", headers=headers
        ).json()["versions"]] == [1]


def test_unrecoverable_legacy_model_explains_missing_target_configuration(client: TestClient, register_and_login):
    token, _ = register_and_login("retrain-no-target", "retrain-no-target@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    dataset_id = _upload(client, token, "no-target-metadata.csv", _classification_csv())
    model = _train_saved_model(client, token, dataset_id)
    with database.SessionLocal() as db:
        stored_model = db.get(Model, uuid.UUID(model["id"]))
        version = stored_model.versions[0]
        version.training_parameters = {
            key: value for key, value in version.training_parameters.items() if key != "target_column"
        }
        db.get(TrainingJob, version.experiment.job_id).target_column = None
        db.commit()

    response = client.get(
        f"/training/models/{model['id']}/retrain/compatibility", headers=headers,
        params={"dataset_id": dataset_id},
    )
    assert response.status_code == 409
    assert "no target_column" in response.json()["detail"]
    assert "Restore that job's target configuration" in response.json()["detail"]


def test_retraining_uses_another_compatible_owned_dataset_and_keeps_feature_contract(client: TestClient, register_and_login):
    token, _ = register_and_login("retrain-alt", "retrain-alt@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    original_id = _upload(client, token, "original-source.csv", _classification_csv())
    model = _train_saved_model(client, token, original_id)
    alternate_lines = _classification_csv(offset=500).splitlines()
    additional_csv = "\n".join(
        ["x,group,target,unused"]
        + [line + (",training-note" if index % 2 == 0 else ",another-note")
           for index, line in enumerate(alternate_lines[1:])]
    ) + "\n"
    selected_id = _upload(client, token, "alternate-compatible.csv", additional_csv)

    checked = client.get(
        f"/training/models/{model['id']}/retrain/compatibility",
        headers=headers,
        params={"dataset_id": selected_id, "preprocessing_mode": "reuse_saved"},
    )
    assert checked.status_code == 200, checked.text
    assert checked.json()["status"] == "compatible_with_changes"
    assert checked.json()["additional_features"] == ["unused"]

    created = client.post(f"/training/models/{model['id']}/retrain", headers=headers, json={
        "algorithms": [model["versions"][0]["algorithm"]], "dataset_id": selected_id,
        "preprocessing_mode": "configure", "preprocessing_enabled": True,
        "preprocessing_config": {"impute_missing": True, "remove_duplicates": True},
    })
    assert created.status_code == 201, created.text
    job = client.get(f"/training/jobs/{created.json()['id']}", headers=headers).json()
    assert job["status"] == "completed", job
    assert job["dataset_id"] == selected_id
    assert job["source_model_id"] == model["id"]
    assert job["experiments"][0]["parameters"]["feature_columns"] == ["x", "group"]
    assert job["experiments"][0]["parameters"]["source_model_version_id"] == model["versions"][0]["id"]

    saved = client.post("/models", headers=headers, json={
        "experiment_id": job["experiments"][0]["id"], "model_id": model["id"],
    })
    assert saved.status_code == 201, saved.text
    versions = saved.json()["versions"]
    assert [item["version_number"] for item in versions] == [2, 1]
    assert versions[0]["training_parameters"]["dataset_id"] == selected_id
    assert versions[0]["training_parameters"]["dataset_name"] == "alternate-compatible.csv"
    assert versions[1]["id"] == model["versions"][0]["id"]


def test_retraining_compatibility_blocks_missing_target_and_required_features(client: TestClient, register_and_login):
    token, _ = register_and_login("retrain-invalid", "retrain-invalid@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    source_id = _upload(client, token, "valid-source.csv", _classification_csv())
    model = _train_saved_model(client, token, source_id)
    missing_target = _upload(client, token, "missing-target.csv", "x,group,other\n1,a,2\n2,b,3\n3,a,4\n4,b,5\n5,a,6\n6,b,7\n")
    missing_feature = _upload(client, token, "missing-feature.csv", "x,target\n1,yes\n2,no\n3,yes\n4,no\n5,yes\n6,no\n")
    for selected_id, expected in ((missing_target, "target column 'target' is missing"),
                                  (missing_feature, "required model feature columns are missing: group")):
        checked = client.get(
            f"/training/models/{model['id']}/retrain/compatibility",
            headers=headers,
            params={"dataset_id": selected_id},
        )
        assert checked.status_code == 200, checked.text
        assert checked.json()["status"] == "incompatible"
        assert any(expected in message.lower() for message in checked.json()["errors"])
        submitted = client.post(f"/training/models/{model['id']}/retrain", headers=headers, json={
            "algorithms": [model["versions"][0]["algorithm"]], "dataset_id": selected_id,
        })
        assert submitted.status_code == 422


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
                           json={"dataset_id": current_id, "model_version_id": model["versions"][0]["id"]})
    assert response.status_code == 201, response.text
    report = response.json()
    assert report["status"] == "drift_detected"
    assert report["result"]["model_version_id"] == model["versions"][0]["id"]
    assert report["result"]["model_version_number"] == model["versions"][0]["version_number"]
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


def test_saved_model_deletion_is_owned_scoped_and_blocked_during_active_retraining(client: TestClient, register_and_login):
    token, _ = register_and_login("model-delete-owner", "model-delete-owner@example.com")
    other_token, _ = register_and_login("model-delete-other", "model-delete-other@example.com")
    dataset_id = _upload(client, token, "model-delete-source.csv", _classification_csv())
    model = _train_saved_model(client, token, dataset_id)
    headers = {"Authorization": f"Bearer {token}"}
    other_headers = {"Authorization": f"Bearer {other_token}"}
    model_id = model["id"]
    artifact_path = Path(model["versions"][0]["model_artifact_path"])
    assert artifact_path.is_file()
    drift = client.post(f"/monitoring/models/{model_id}/drift", headers=headers,
                        json={"dataset_id": dataset_id})
    assert drift.status_code == 201, drift.text
    assert client.delete(f"/models/{model_id}", headers=other_headers).status_code == 404

    retraining = client.post(f"/training/models/{model_id}/retrain", headers=headers,
                             json={"algorithms": ["Logistic Regression"]})
    assert retraining.status_code == 201, retraining.text
    retraining_id = uuid.UUID(retraining.json()["id"])
    with database.SessionLocal() as db:
        job = db.get(TrainingJob, retraining_id)
        assert job is not None
        job.status = JobStatus.running
        db.commit()

    blocked = client.delete(f"/models/{model_id}", headers=headers)
    assert blocked.status_code == 409
    assert client.get(f"/models/{model_id}", headers=headers).status_code == 200

    with database.SessionLocal() as db:
        job = db.get(TrainingJob, retraining_id)
        assert job is not None
        job.status = JobStatus.cancelled
        db.commit()
    deleted = client.delete(f"/models/{model_id}", headers=headers)
    assert deleted.status_code == 204
    assert client.get(f"/models/{model_id}", headers=headers).status_code == 404
    assert client.get("/models", headers=headers).json()["count"] == 0
    assert client.get(f"/datasets/{dataset_id}", headers=headers).status_code == 200
    assert client.get(f"/datasets/{dataset_id}/file", headers=headers).status_code == 200
    assert client.get("/monitoring/drift-reports", headers=headers).json()["count"] == 0
    assert client.get("/training/jobs", headers=headers).json()["count"] == 2
    assert artifact_path.is_file()


def _retrain_and_save_version(client: TestClient, headers: dict[str, str], model: dict, dataset_id: str) -> dict:
    retraining = client.post(f"/training/models/{model['id']}/retrain", headers=headers, json={
        "algorithms": [model["versions"][0]["algorithm"]], "dataset_id": dataset_id,
    })
    assert retraining.status_code == 201, retraining.text
    job = client.get(f"/training/jobs/{retraining.json()['id']}", headers=headers).json()
    assert job["status"] == "completed", job
    saved = client.post("/models", headers=headers, json={
        "experiment_id": job["experiments"][0]["id"], "model_id": model["id"],
    })
    assert saved.status_code == 201, saved.text
    return saved.json()


def test_delete_individual_model_version_keeps_gaps_identity_artifacts_and_default_prediction(client: TestClient, register_and_login):
    token, _ = register_and_login("version-delete-owner", "version-delete-owner@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    dataset_id = _upload(client, token, "version-delete.csv", _classification_csv())
    model = _train_saved_model(client, token, dataset_id)
    model_id = model["id"]
    v1 = model["versions"][0]
    saved_v2 = _retrain_and_save_version(client, headers, model, dataset_id)
    v2 = saved_v2["versions"][0]
    saved_v3 = _retrain_and_save_version(client, headers, saved_v2, dataset_id)
    v3 = saved_v3["versions"][0]
    assert [item["version_number"] for item in saved_v3["versions"]] == [3, 2, 1]

    v1_artifact = Path(v1["model_artifact_path"])
    v2_artifact = Path(v2["model_artifact_path"])
    v3_artifact = Path(v3["model_artifact_path"])
    assert all(path.is_file() for path in (v1_artifact, v2_artifact, v3_artifact))
    dataset_before = client.get(f"/datasets/{dataset_id}", headers=headers).json()

    removed_v2 = client.delete(f"/models/{model_id}/versions/{v2['id']}", headers=headers)
    assert removed_v2.status_code == 200, removed_v2.text
    assert removed_v2.json()["id"] == model_id
    assert [item["version_number"] for item in removed_v2.json()["versions"]] == [3, 1]
    assert v2["id"] not in {item["id"] for item in removed_v2.json()["versions"]}
    assert v1_artifact.is_file() and v3_artifact.is_file()
    assert not v2_artifact.exists()
    assert client.get(f"/datasets/{dataset_id}", headers=headers).json() == dataset_before
    assert client.delete(f"/models/{model_id}/versions/{v2['id']}", headers=headers).status_code == 404
    with database.SessionLocal() as db:
        deleted_candidate = db.get(Experiment, uuid.UUID(v2["experiment_id"]))
        assert deleted_candidate is not None
        assert deleted_candidate.parameters["saved_model_version_deleted"] is True
        assert deleted_candidate.parameters["deleted_saved_model_version_number"] == 2
        assert deleted_candidate.model_artifact_path is None
    assert any(event["event_type"] == "model_version_deleted"
               for event in client.get("/monitoring/events", headers=headers).json()["items"])

    # The remaining explicit versions work, and no-version prediction uses the
    # highest still-present version rather than a deleted record.
    for version_id in (v1["id"], v3["id"]):
        schema = client.get(f"/models/{model_id}/prediction-schema?version_id={version_id}", headers=headers)
        assert schema.status_code == 200, schema.text
        row = {feature["name"]: (12 if feature["type"] == "number" else feature["categories"][0])
               for feature in schema.json()["features"]}
        prediction = client.post(f"/models/{model_id}/predict", headers=headers,
                                 json={"rows": [row], "version_id": version_id})
        assert prediction.status_code == 200, prediction.text
        assert prediction.json()["version_id"] == version_id
    latest_schema = client.get(f"/models/{model_id}/prediction-schema", headers=headers)
    assert latest_schema.status_code == 200 and latest_schema.json()["version_id"] == v3["id"]

    # Removing the latest falls back to v1. The persisted allocator keeps v4
    # after deleting v2 and v3 instead of reusing or renumbering either ID.
    removed_v3 = client.delete(f"/models/{model_id}/versions/{v3['id']}", headers=headers)
    assert removed_v3.status_code == 200
    assert [item["version_number"] for item in removed_v3.json()["versions"]] == [1]
    assert client.get(f"/models/{model_id}/prediction-schema", headers=headers).json()["version_id"] == v1["id"]
    saved_v4 = _retrain_and_save_version(client, headers, removed_v3.json(), dataset_id)
    assert saved_v4["id"] == model_id
    assert [item["version_number"] for item in saved_v4["versions"]] == [4, 1]
    assert saved_v4["versions"][1]["id"] == v1["id"]

    # The only remaining original version can be removed without deleting the
    # saved model row or its source dataset.
    removed_v4 = client.delete(f"/models/{model_id}/versions/{saved_v4['versions'][0]['id']}", headers=headers)
    assert removed_v4.status_code == 200
    removed_v1 = client.delete(f"/models/{model_id}/versions/{v1['id']}", headers=headers)
    assert removed_v1.status_code == 200
    assert removed_v1.json()["id"] == model_id and removed_v1.json()["versions"] == []
    assert client.get(f"/models/{model_id}", headers=headers).status_code == 200
    assert client.get(f"/models/{model_id}/prediction-schema", headers=headers).status_code == 409
    assert client.get(f"/datasets/{dataset_id}", headers=headers).status_code == 200


def test_version_delete_does_not_remove_artifact_shared_by_another_version(client: TestClient, register_and_login):
    token, _ = register_and_login("version-shared-artifact", "version-shared-artifact@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    dataset_id = _upload(client, token, "version-shared.csv", _classification_csv())
    model = _train_saved_model(client, token, dataset_id)
    saved_v2 = _retrain_and_save_version(client, headers, model, dataset_id)
    v1, v2 = saved_v2["versions"][1], saved_v2["versions"][0]
    shared_artifact = Path(v1["model_artifact_path"])
    assert shared_artifact.is_file()

    # Simulate a legacy/shared artifact reference: both version records and the
    # candidate's experiment now reference v1's file.
    with database.SessionLocal() as db:
        v2_row = db.get(ModelVersion, uuid.UUID(v2["id"]))
        v2_experiment = db.get(Experiment, uuid.UUID(v2["experiment_id"]))
        assert v2_row is not None and v2_experiment is not None
        v2_row.model_artifact_path = str(shared_artifact)
        v2_experiment.model_artifact_path = str(shared_artifact)
        db.commit()

    removed = client.delete(f"/models/{model['id']}/versions/{v2['id']}", headers=headers)
    assert removed.status_code == 200, removed.text
    assert [item["id"] for item in removed.json()["versions"]] == [v1["id"]]
    assert shared_artifact.is_file()
    prediction_schema = client.get(f"/models/{model['id']}/prediction-schema", headers=headers)
    assert prediction_schema.status_code == 200
    row = {feature["name"]: (12 if feature["type"] == "number" else feature["categories"][0])
           for feature in prediction_schema.json()["features"]}
    assert client.post(f"/models/{model['id']}/predict", headers=headers,
                       json={"rows": [row], "version_id": v1["id"]}).status_code == 200


def test_model_version_delete_checks_ownership_missing_ids_and_active_retraining(client: TestClient, register_and_login):
    token, _ = register_and_login("version-delete-guard", "version-delete-guard@example.com")
    other_token, _ = register_and_login("version-delete-foreign", "version-delete-foreign@example.com")
    headers = {"Authorization": f"Bearer {token}"}
    other_headers = {"Authorization": f"Bearer {other_token}"}
    dataset_id = _upload(client, token, "version-delete-guard.csv", _classification_csv())
    model = _train_saved_model(client, token, dataset_id)
    version = model["versions"][0]
    assert client.delete(f"/models/{model['id']}/versions/{version['id']}", headers=other_headers).status_code == 404
    assert client.delete(f"/models/{model['id']}/versions/{uuid.uuid4()}", headers=headers).status_code == 404

    retraining = client.post(f"/training/models/{model['id']}/retrain", headers=headers,
                             json={"algorithms": [version["algorithm"]], "dataset_id": dataset_id})
    assert retraining.status_code == 201, retraining.text
    job_id = uuid.UUID(retraining.json()["id"])
    with database.SessionLocal() as db:
        job = db.get(TrainingJob, job_id)
        assert job is not None
        job.status = JobStatus.running
        db.commit()
    blocked = client.delete(f"/models/{model['id']}/versions/{version['id']}", headers=headers)
    assert blocked.status_code == 409
    assert client.get(f"/models/{model['id']}", headers=headers).json()["versions"][0]["id"] == version["id"]
    with database.SessionLocal() as db:
        job = db.get(TrainingJob, job_id)
        assert job is not None
        job.status = JobStatus.cancelled
        db.commit()
    allowed = client.delete(f"/models/{model['id']}/versions/{version['id']}", headers=headers)
    assert allowed.status_code == 200 and allowed.json()["versions"] == []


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
