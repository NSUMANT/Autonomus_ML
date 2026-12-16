"""Run against the Compose API container to verify PostgreSQL monitoring/retraining.

This script creates a short-lived test account and deletes its database records,
uploaded CSVs, and model artifacts in a finally block.
"""
from __future__ import annotations

import time
import uuid
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import requests
from sqlalchemy import delete, select

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import create_access_token, hash_password
from app.models import Dataset, Model, User

API = "http://127.0.0.1:8000"


def call(method: str, path: str, token: str, *, json=None, files=None):
    response = requests.request(method, f"{API}{path}", headers={"Authorization": f"Bearer {token}"},
                                json=json, files=files, timeout=45)
    if not response.ok:
        raise AssertionError(f"{method} {path}: {response.status_code} {response.text}")
    return response.json() if response.content else None


def poll_job(token: str, job_id: str) -> dict:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        job = call("GET", f"/training/jobs/{job_id}", token)
        if job["status"] in {"completed", "partially_completed", "failed", "cancelled"}:
            return job
        time.sleep(0.25)
    raise AssertionError(f"Job {job_id} did not reach a terminal state")


def dataset_csv(offset: int) -> str:
    rows = ["x,segment,target"]
    for index in range(120):
        rows.append(f"{index + offset},{'low' if index < 60 else 'high'},{'no' if index < 60 else 'yes'}")
    return "\n".join(rows) + "\n"


def incompatible_csv() -> str:
    return "segment,target\nlow,no\nhigh,yes\n"


def upload(token: str, name: str, content: str) -> dict:
    return call("POST", "/datasets/upload", token,
                files={"file": (name, content.encode(), "text/csv")})


def main() -> None:
    username_suffix = uuid.uuid4().hex[:12]
    with SessionLocal() as db:
        user = User(username=f"monitor-smoke-{username_suffix}",
                    email=f"monitor-smoke-{username_suffix}@example.invalid",
                    hashed_password=hash_password("Temporary-monitor-smoke-123!"))
        db.add(user)
        db.commit()
        user_id = user.id
    token = create_access_token(user_id)
    dataset_paths: list[Path] = []
    artifact_root = (settings.upload_dir / "models" / str(user_id)).resolve()
    try:
        reference = upload(token, "monitor-reference.csv", dataset_csv(0))
        shifted = upload(token, "monitor-shifted.csv", dataset_csv(10000))
        incompatible = upload(token, "monitor-incompatible.csv", incompatible_csv())
        with SessionLocal() as db:
            for dataset_id in (uuid.UUID(reference["id"]), uuid.UUID(shifted["id"]), uuid.UUID(incompatible["id"])):
                dataset = db.get(Dataset, dataset_id)
                dataset_paths.append((settings.upload_dir / dataset.storage_key).resolve())

        initial = call("POST", "/training/jobs", token, json={
            "dataset_id": reference["id"], "target_column": "target", "problem_type": "classification",
            "algorithms": ["Logistic Regression", "XGBoost"], "test_size": 0.2, "random_state": 42,
        })
        initial_job = poll_job(token, initial["id"])
        assert initial_job["job_type"] == "initial" and initial_job["status"] == "completed"
        assert initial_job["progress_percentage"] == 100
        assert initial_job["experiments"][0]["metrics"].get("f1") is not None
        assert initial_job["experiments"][0]["mlflow_run_id"]
        xgboost_candidate = next(item for item in initial_job["experiments"] if item["algorithm"] == "XGBoost")
        assert xgboost_candidate["status"] == "completed"
        assert xgboost_candidate["parameters"]["estimator_parameters"]["missing"] is None
        assert xgboost_candidate["metrics"].get("f1") is not None
        assert xgboost_candidate["model_artifact_path"]
        mlflow_run = call("GET", f"/training/candidates/{initial_job['experiments'][0]['id']}/mlflow", token)
        assert mlflow_run["available"] and mlflow_run["status"] == "FINISHED", mlflow_run
        xgboost_mlflow = call("GET", f"/training/candidates/{xgboost_candidate['id']}/mlflow", token)
        assert xgboost_mlflow["available"] and xgboost_mlflow["status"] == "FINISHED", xgboost_mlflow

        events = call("GET", "/monitoring/events", token)["items"]
        event_types = {item["event_type"] for item in events}
        assert {"training_queued", "training_started", "training_completed"} <= event_types
        notifications = call("GET", "/monitoring/notifications?unread_only=true", token)
        completed_notification = next(item for item in notifications["items"] if item["event_type"] == "training_completed")
        call("PATCH", f"/monitoring/notifications/{completed_notification['id']}/read", token)

        comparison = call("GET", f"/training/jobs/{initial_job['id']}/comparison", token)
        assert comparison["recommended_candidate_id"] in {item["id"] for item in initial_job["experiments"]}
        saved = call("POST", "/models", token, json={
            "experiment_id": initial_job["experiments"][0]["id"], "name": "Monitoring smoke model",
        })
        model_id = saved["id"]

        baseline = call("POST", f"/monitoring/models/{model_id}/drift", token,
                        json={"dataset_id": reference["id"]})
        shifted_report = call("POST", f"/monitoring/models/{model_id}/drift", token,
                              json={"dataset_id": shifted["id"]})
        assert baseline["status"] == "no_drift"
        assert shifted_report["status"] == "drift_detected"
        assert shifted_report["result"]["model_prediction_drift"]["available"]
        failed_assessment = call("POST", f"/monitoring/models/{model_id}/drift", token,
                                 json={"dataset_id": incompatible["id"]})
        assert failed_assessment["status"] == "assessment_failed"
        assert "missing required training features: x" in failed_assessment["result"]["compatibility"]["message"]
        assert call("GET", "/monitoring/drift-reports", token)["count"] == 3

        retraining = call("POST", f"/training/models/{model_id}/retrain", token, json={
            "algorithms": ["Decision Tree", "Logistic Regression"], "test_size": 0.25, "random_state": 13,
        })
        retrained_job = poll_job(token, retraining["id"])
        assert retrained_job["job_type"] == "retraining"
        assert retrained_job["source_model_id"] == model_id
        assert retrained_job["status"] == "completed" and retrained_job["progress_percentage"] == 100
        retrain_notice = next(item for item in call("GET", "/monitoring/notifications", token)["items"]
                              if item["event_type"] == "retraining_completed")
        assert "No new model version exists" in retrain_notice["description"]

        def save_version(candidate_id: str):
            return call("POST", "/models", token, json={
                "experiment_id": candidate_id, "name": "Monitoring smoke model", "model_id": model_id,
            })

        with ThreadPoolExecutor(max_workers=2) as pool:
            saved_versions = list(pool.map(save_version, [item["id"] for item in retrained_job["experiments"]]))
        versions = call("GET", f"/models/{model_id}/versions", token)["versions"]
        assert [item["version_number"] for item in versions] == [3, 2, 1]
        assert len({item["version_number"] for item in versions}) == 3
        saved_notifications = call("GET", "/monitoring/notifications", token)["items"]
        version_notices = [item for item in saved_notifications if item["event_type"] == "retraining_version_saved"]
        assert len(version_notices) == 2 and all("v2" in item["title"] or "v3" in item["title"] for item in version_notices)
        assert all(item["metrics"] and Path(item["model_artifact_path"]).is_file() for item in versions)
        prediction_schema = call("GET", f"/models/{model_id}/prediction-schema", token)
        prediction_row = {}
        for feature in prediction_schema["features"]:
            prediction_row[feature["name"]] = 12 if feature["type"] == "number" else (feature["categories"] or ["low"])[0]
        prediction = call("POST", f"/models/{model_id}/predict", token, json={"rows": [prediction_row]})
        assert len(prediction["predictions"]) == 1

        before_clear_events = call("GET", "/monitoring/events", token)["count"]
        notifications_cleared = call("DELETE", "/monitoring/notifications", token)
        assert notifications_cleared["cleared_count"] > 0
        assert call("GET", "/monitoring/notifications", token)["unread_count"] == 0
        assert call("GET", "/monitoring/events", token)["count"] == before_clear_events
        activity_cleared = call("DELETE", "/monitoring/events/activity", token)
        assert activity_cleared["cleared_count"] == before_clear_events
        jobs_cleared = call("DELETE", "/monitoring/jobs/history", token)
        assert jobs_cleared["cleared_count"] == 2 and jobs_cleared["active_count"] == 0
        assert call("GET", "/monitoring/jobs", token)["count"] == 0
        assert call("GET", "/training/jobs", token)["count"] == 2
        assert len(call("GET", f"/models/{model_id}/versions", token)["versions"]) == 3
        mlflow_after_clear = call("GET", f"/training/candidates/{xgboost_candidate['id']}/mlflow", token)
        assert mlflow_after_clear["available"] and mlflow_after_clear["status"] == "FINISHED"
        assert mlflow_after_clear["artifacts"]
        print({"initial_job": initial_job["status"], "initial_progress": initial_job["progress_percentage"],
               "candidate_metrics": initial_job["experiments"][0]["metrics"],
               "mlflow_run_status": mlflow_run["status"], "xgboost_json_missing": xgboost_candidate["parameters"]["estimator_parameters"]["missing"],
               "xgboost_mlflow_status": xgboost_mlflow["status"],
               "baseline_drift": baseline["status"], "shifted_drift": shifted_report["status"],
               "incompatible_drift": failed_assessment["status"],
               "model_output_drift_available": shifted_report["result"]["model_prediction_drift"]["available"],
               "retraining_job": retrained_job["status"], "model_versions": [item["version_number"] for item in versions],
               "concurrent_version_saves": len(saved_versions), "jobs_cleared": jobs_cleared["cleared_count"],
               "saved_version_artifacts": all(Path(item["model_artifact_path"]).is_file() for item in versions),
               "saved_version_prediction": prediction["predictions"][0],
               "mlflow_artifacts_after_clear": len(mlflow_after_clear["artifacts"]),
               "activity_events": len(events), "notification_unread_count_after_read":
                   call("GET", "/monitoring/notifications?unread_only=true", token)["unread_count"]})
    finally:
        with SessionLocal() as db:
            db.execute(delete(User).where(User.id == user_id))
            db.commit()
        for path in dataset_paths:
            if settings.upload_dir.resolve() in path.parents:
                path.unlink(missing_ok=True)
        if settings.upload_dir.resolve() / "models" in artifact_root.parents:
            shutil.rmtree(artifact_root, ignore_errors=True)


if __name__ == "__main__":
    main()
