"""Self-cleaning Compose smoke for isolated workers, cancellation, and active-job conflicts."""
from __future__ import annotations

import csv
from concurrent.futures import ThreadPoolExecutor
import io
import json
import threading
import time
import urllib.error
import urllib.request
import uuid

from sqlalchemy import select

from app.api.training import _worker_command_matches
from app.core import database
from app.core.config import settings
from app.models import Dataset, Experiment, PreprocessedDataset, TrainingJob, User


BASE_URL = "http://127.0.0.1:8000"
PASSWORD = "live-worker-smoke-password"


def api(method: str, path: str, *, token: str | None = None, body=None, content_type="application/json"):
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    data = body
    if content_type == "application/json" and body is not None:
        data = json.dumps(body).encode()
    if content_type:
        headers["Content-Type"] = content_type
    request = urllib.request.Request(BASE_URL + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = response.read()
            return response.status, json.loads(payload) if payload else None
    except urllib.error.HTTPError as error:
        payload = error.read()
        return error.code, json.loads(payload) if payload else None


def upload_csv(token: str, contents: bytes, filename: str) -> dict:
    boundary = f"----worker-smoke-{uuid.uuid4().hex}"
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
            "Content-Type: text/csv\r\n\r\n").encode() + contents + f"\r\n--{boundary}--\r\n".encode()
    status, result = api("POST", "/datasets/upload", token=token, body=body,
                         content_type=f"multipart/form-data; boundary={boundary}")
    assert status == 201, result
    return result


def wait_job(token: str, job_id: str, predicate, timeout: float = 20) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status, job = api("GET", f"/training/jobs/{job_id}", token=token)
        assert status == 200, job
        if predicate(job):
            return job
        if job["status"] in {"completed", "partially_completed", "failed", "cancelled"}:
            break
        time.sleep(0.05)
    raise AssertionError(f"Job {job_id} did not reach the expected state")


def create_job(token: str, dataset_id: str) -> tuple[int, dict]:
    return api("POST", "/training/jobs", token=token, body={
        "dataset_id": dataset_id,
        "target_column": "target",
        "problem_type": "classification",
        "preprocessing_enabled": True,
        "algorithms": ["Random Forest"],
        "test_size": 0.2,
        "random_state": 13,
    })


def worker_details(job_id: str) -> tuple[int | None, str | None]:
    with database.SessionLocal() as db:
        job = db.get(TrainingJob, uuid.UUID(job_id))
        return (job.worker_pid, job.worker_token) if job else (None, None)


def cancel_and_measure(token: str, job_id: str) -> float:
    started = time.monotonic()
    status, result = api("POST", f"/training/jobs/{job_id}/cancel", token=token)
    assert status == 200, result
    job = result
    if job["status"] != "cancelled":
        job = wait_job(token, job_id, lambda value: value["status"] == "cancelled", timeout=5)
    elapsed = time.monotonic() - started
    assert job["status"] == "cancelled", job
    assert all(candidate["status"] in {"completed", "cancelled"} for candidate in job["experiments"])
    return elapsed


def main() -> None:
    suffix = uuid.uuid4().hex[:10]
    email = f"worker-{suffix}@example.com"
    username = f"worker-{suffix}"
    token = None
    user_id = None
    dataset_id = None
    job_ids: list[str] = []
    contents = io.StringIO()
    writer = csv.writer(contents)
    writer.writerow(["feature_a", "feature_b", "feature_c", "target"])
    for index in range(65_000):
        a = (index * 17 % 1009) / 1009
        b = (index * 31 % 1013) / 1013
        c = (index * 47 % 1019) / 1019
        writer.writerow([a, b, c, int(a + b + c > 1.5)])
    csv_bytes = contents.getvalue().encode()

    try:
        status, registered = api("POST", "/auth/register", body={
            "username": username, "email": email, "password": PASSWORD,
        })
        assert status == 201, registered
        status, logged_in = api("POST", "/auth/login", body={"email": email, "password": PASSWORD})
        assert status == 200, logged_in
        token = logged_in["access_token"]
        user_id = logged_in["user"]["id"]
        dataset = upload_csv(token, csv_bytes, "worker-cancel-smoke.csv")
        dataset_id = dataset["id"]

        status, first = create_job(token, dataset_id)
        assert status == 201, first
        job_ids.append(first["id"])
        running = wait_job(token, first["id"], lambda value: value["status"] == "running" and
                           any(item.get("stage") == "fit_started" for item in value.get("execution_logs", [])), timeout=20)
        api_started = time.monotonic()
        api_status, _ = api("GET", "/")
        api_response_seconds = time.monotonic() - api_started
        assert api_status == 200 and api_response_seconds < 1.0, (api_status, api_response_seconds)
        pid, worker_token = worker_details(first["id"])
        assert pid and worker_token and _worker_command_matches(pid, worker_token), (running, pid)
        time.sleep(0.1)
        first_latency = cancel_and_measure(token, first["id"])
        assert first_latency <= 3.0, f"Cancellation took {first_latency:.3f}s"
        assert not _worker_command_matches(pid, worker_token), "The isolated estimator worker is still running"

        status, second = create_job(token, dataset_id)
        assert status == 201, second
        job_ids.append(second["id"])
        wait_job(token, second["id"], lambda value: value["status"] == "running", timeout=10)
        status, conflict = create_job(token, dataset_id)
        assert status == 409, conflict
        detail = conflict["detail"]
        assert detail["active_job_id"] == second["id"]
        assert detail["active_job_status"] in {"pending", "running"}
        second_latency = cancel_and_measure(token, second["id"])
        assert second_latency <= 3.0, f"Cancellation took {second_latency:.3f}s"

        barrier = threading.Barrier(2)
        def simultaneous_submit():
            barrier.wait(timeout=5)
            return create_job(token, dataset_id)
        with ThreadPoolExecutor(max_workers=2) as executor:
            submissions = list(executor.map(lambda _index: simultaneous_submit(), range(2)))
        accepted = [(status, value) for status, value in submissions if status == 201]
        rejected = [(status, value) for status, value in submissions if status == 409]
        assert len(accepted) == 1 and len(rejected) == 1, submissions
        raced_job = accepted[0][1]
        job_ids.append(raced_job["id"])
        assert rejected[0][1]["detail"]["active_job_id"] == raced_job["id"]
        wait_job(token, raced_job["id"], lambda value: value["status"] == "running" and
                 any(item.get("stage") == "fit_started" for item in value.get("execution_logs", [])), timeout=20)
        third_latency = cancel_and_measure(token, raced_job["id"])
        assert third_latency <= 3.0, f"Cancellation took {third_latency:.3f}s"

        print(json.dumps({
            "worker_pid_verified": True,
            "first_worker_stopped": True,
            "first_cancellation_seconds": round(first_latency, 3),
            "api_root_response_during_fit_seconds": round(api_response_seconds, 3),
            "second_cancellation_seconds": round(second_latency, 3),
            "simultaneous_submission_statuses": sorted(status for status, _ in submissions),
            "third_cancellation_seconds": round(third_latency, 3),
            "duplicate_submission_status": 409,
            "database_schema": "PostgreSQL",
        }))
    finally:
        if token:
            for job_id in job_ids:
                try:
                    status, job = api("GET", f"/training/jobs/{job_id}", token=token)
                    if status == 200 and job["status"] in {"pending", "running", "cancelling"}:
                        api("POST", f"/training/jobs/{job_id}/cancel", token=token)
                        wait_job(token, job_id, lambda value: value["status"] in {"cancelled", "failed", "completed"}, timeout=5)
                except Exception:
                    pass
        if user_id:
            with database.SessionLocal() as db:
                user = db.get(User, uuid.UUID(user_id))
                if user:
                    with db.no_autoflush:
                        run_ids = list(db.scalars(select(Experiment.mlflow_run_id).join(TrainingJob)
                                                  .where(TrainingJob.user_id == user.id,
                                                         Experiment.mlflow_run_id.is_not(None))))
                        originals = list(db.scalars(select(Dataset).where(Dataset.user_id == user.id)))
                        versions = list(db.scalars(select(PreprocessedDataset).where(PreprocessedDataset.user_id == user.id)))
                        upload_paths = [settings.upload_dir / item.storage_key for item in [*originals, *versions]]
                        db.delete(user)
                        db.commit()
                    for path in upload_paths:
                        path.unlink(missing_ok=True)
                    for run_id in run_ids:
                        try:
                            from mlflow.tracking import MlflowClient
                            MlflowClient(tracking_uri=settings.mlflow_tracking_uri).delete_run(run_id)
                        except Exception:
                            pass
                    import shutil
                    shutil.rmtree(settings.upload_dir / "models" / user_id, ignore_errors=True)
            if job_ids:
                (settings.upload_dir / "worker_logs" / f"{job_ids[0]}.log").unlink(missing_ok=True)
                if len(job_ids) > 1:
                    (settings.upload_dir / "worker_logs" / f"{job_ids[1]}.log").unlink(missing_ok=True)


if __name__ == "__main__":
    main()
