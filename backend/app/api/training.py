"""Initial training job endpoints and the background training runner."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import APIRouter, BackgroundTasks, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.api.dataset_access import (
    dataset_path,
    get_owned_dataset,
    get_owned_version_for_dataset,
    read_frame,
)
from app.api.dependencies import CurrentUser, DbSession
from app.core import database
from app.core.config import settings
from app.core.json_safety import normalize_json
from app.core.monitoring_events import add_event
from app.models import (
    Dataset,
    Experiment,
    JobStatus,
    Model,
    ModelVersion,
    PreprocessedDataset,
    ProblemType,
    TrainingJob,
    User,
)
from app.schemas import RetrainingRequest, TrainingJobCreate, TrainingJobList, TrainingJobRead
from ml_engine.training.engine import TrainingError, algorithms_for, train_candidate
from ml_engine.training.mlflow_tracking import finish_run, start_run

router = APIRouter(prefix="/training", tags=["training"])
_worker_processes: dict[uuid.UUID, tuple[subprocess.Popen, str]] = {}
_worker_processes_lock = threading.Lock()
_training_launcher = ThreadPoolExecutor(
    max_workers=max(1, settings.max_training_workers), thread_name_prefix="training-worker-launcher"
)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _error_text(error: Exception) -> str:
    message = str(error).strip() or error.__class__.__name__
    return message[:1000]


def _candidate_event(db, job: TrainingJob, algorithm: str, stage: str, seconds: float | None = None) -> None:
    entry: dict[str, Any] = {
        "time": _now().isoformat(), "algorithm": algorithm, "stage": stage,
        "message": f"{algorithm}: {stage}",
    }
    if seconds is not None:
        entry["elapsed_seconds"] = round(float(seconds), 3)
    job.execution_logs = normalize_json([*(job.execution_logs or []), entry])


def _column_names(columns: list[dict[str, Any]]) -> list[str]:
    return [str(column.get("name")) for column in columns if column.get("name")]


def _get_owned_job(db, user_id: uuid.UUID, job_id: uuid.UUID) -> TrainingJob:
    job = db.scalar(
        select(TrainingJob)
        .where(TrainingJob.id == job_id, TrainingJob.user_id == user_id)
        .options(selectinload(TrainingJob.experiments))
    )
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Training job not found")
    return job


def _lock_user_and_reject_active_job(db, user_id: uuid.UUID) -> None:
    """Serialize submissions for a user and reject all active initial/retraining jobs.

    PostgreSQL's row lock is held until the new job transaction commits, so two
    simultaneous requests for the same user cannot both pass this check.
    """
    db.scalar(select(User).where(User.id == user_id).with_for_update())
    jobs = list(db.scalars(
        select(TrainingJob)
        .where(
            TrainingJob.user_id == user_id,
            TrainingJob.status.in_((JobStatus.pending, JobStatus.running, JobStatus.cancelling)),
        )
        .order_by(TrainingJob.created_at.asc())
    ))
    if jobs:
        active = [{"id": str(item.id), "status": getattr(item.status, "value", item.status)} for item in jobs]
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": "Training already in progress. Complete or cancel the existing training job before starting a new one.",
                "active_job_id": active[0]["id"],
                "active_job_status": active[0]["status"],
                "active_jobs": active,
            },
        )


def _load_job_frame(db, job: TrainingJob) -> pd.DataFrame:
    if job.source_version_id is not None:
        version = db.scalar(
            select(PreprocessedDataset).where(
                PreprocessedDataset.id == job.source_version_id,
                PreprocessedDataset.user_id == job.user_id,
                PreprocessedDataset.source_dataset_id == job.dataset_id,
            )
        )
        if version is None:
            raise TrainingError("The selected processed dataset version is no longer available")
        return read_frame(settings.upload_dir / version.storage_key)

    dataset = db.scalar(
        select(Dataset).where(Dataset.id == job.dataset_id, Dataset.user_id == job.user_id)
    )
    if dataset is None:
        raise TrainingError("The training dataset is no longer available")
    return read_frame(dataset_path(dataset))


def run_training_job(job_id: uuid.UUID) -> None:
    """Train every experiment for a job in the background.

    A separate database session is used because this runs outside the request
    lifecycle. Failures are recorded per candidate so one bad algorithm does
    not discard the other results.
    """
    db = database.SessionLocal()
    try:
        job = db.scalar(
            select(TrainingJob)
            .where(TrainingJob.id == job_id)
            .options(selectinload(TrainingJob.experiments))
            .with_for_update()
        )
        if job is None:
            return

        if job.status in (JobStatus.completed, JobStatus.partially_completed, JobStatus.failed, JobStatus.cancelled):
            return
        if job.cancellation_requested or job.status == JobStatus.cancelling:
            job.status = JobStatus.cancelled
            job.completed_at = _now()
            job.progress_percentage = 0
            for candidate in job.experiments:
                if candidate.status == JobStatus.pending:
                    candidate.status = JobStatus.cancelled
                    candidate.error_message = "Cancelled before execution"
                    candidate.completed_at = _now()
            add_event(db, user_id=job.user_id, event_type="training_cancelled", title="Training cancelled",
                      description=f"Training job {job.id} was cancelled before execution.", status="cancelled",
                      entity_type="training_job", entity_id=job.id, severity="warning", is_notification=True)
            db.commit()
            return
        started = time.monotonic()
        job.status = JobStatus.running
        job.started_at = _now()
        job.progress_percentage = 0
        job.execution_logs = [{"time": _now().isoformat(), "message": "Training started"}]
        job.error_message = None
        add_event(db, user_id=job.user_id,
                  event_type="retraining_started" if job.job_type == "retraining" else "training_started",
                  title="Retraining started" if job.job_type == "retraining" else "Training started",
                  description=f"{job.job_type.title()} job {job.id} started with {len(job.experiments)} candidates.",
                  status="running", entity_type="training_job", entity_id=job.id,
                  is_notification=True)
        db.commit()

        try:
            frame = _load_job_frame(db, job)
        except Exception as error:
            message = _error_text(error)
            for experiment in job.experiments:
                experiment.status = JobStatus.failed
                experiment.error_message = message
                experiment.metrics = {}
                experiment.model_artifact_path = None
                experiment.preprocessing_artifact_path = None
                experiment.completed_at = _now()
            job.status = JobStatus.failed
            job.error_message = message
            job.current_algorithm = None
            job.execution_logs = (job.execution_logs or []) + [{"time": _now().isoformat(), "message": f"Training data preparation failed: {message}"}]
            job.completed_at = _now()
            # No candidate was scheduled, so this is a failed job with zero
            # candidate progress rather than 100% completed attempts.
            job.progress_percentage = 0
            add_event(db, user_id=job.user_id,
                      event_type="retraining_failed" if job.job_type == "retraining" else "training_failed",
                      title="Retraining failed" if job.job_type == "retraining" else "Training failed",
                      description=f"Training data preparation failed: {message}",
                      status="failed", entity_type="training_job", entity_id=job.id,
                      severity="error", is_notification=True)
            db.commit()
            return

        output_dir = settings.upload_dir / "models" / str(job.user_id)
        # A candidate can fail before train_candidate creates this directory.
        # Prepare it here so recording the failure cannot abort later candidates.
        output_dir.mkdir(parents=True, exist_ok=True)
        candidate_ids = [candidate.id for candidate in job.experiments]
        total = len(candidate_ids)
        for index, candidate_id in enumerate(candidate_ids):
            experiment = db.get(Experiment, candidate_id)
            if experiment is None:
                continue
            db.refresh(job)
            if job.cancellation_requested:
                experiment.status = JobStatus.cancelled
                experiment.error_message = "Cancelled by user"
                experiment.completed_at = _now()
                db.commit()
                continue
            experiment.status = JobStatus.running
            job.current_algorithm = experiment.algorithm
            job.execution_logs = (job.execution_logs or []) + [{"time": _now().isoformat(), "message": f"Training {experiment.algorithm}"}]
            _candidate_event(db, job, experiment.algorithm, "candidate_started", 0.0)
            db.commit()
            ml_params = normalize_json(dict(experiment.parameters or {}))
            mlflow_started = time.monotonic()
            try:
                mlflow_client, mlflow_run, tracking_warning = start_run(
                    job_id=str(job.id), candidate_id=str(experiment.id), user_id=str(job.user_id),
                    algorithm=experiment.algorithm,
                    problem_type=str(getattr(job.problem_type, "value", job.problem_type)),
                    dataset_id=str(job.dataset_id),
                    dataset_version_id=str(job.source_version_id) if job.source_version_id else None,
                    target_column=job.target_column or "", parameters=ml_params,
                )
            except Exception as tracking_error:
                # Tracking is supplementary: a client/adaptor failure must not
                # prevent this candidate or later candidates from training.
                mlflow_client, mlflow_run = None, None
                tracking_warning = f"MLflow run creation failed: {_error_text(tracking_error)}"
            _candidate_event(db, job, experiment.algorithm,
                             "mlflow_run_created" if mlflow_run is not None else "mlflow_run_creation_failed",
                             time.monotonic() - mlflow_started)
            if mlflow_run is not None:
                experiment.mlflow_run_id = mlflow_run.info.run_id
                experiment.mlflow_experiment_id = mlflow_run.info.experiment_id
            if tracking_warning:
                job.execution_logs = (job.execution_logs or []) + [{"time": _now().isoformat(), "message": tracking_warning}]
                db.commit()
            candidate_started_at = _now()
            candidate_started_clock = time.monotonic()
            def record_stage(stage: str, seconds: float) -> None:
                _candidate_event(db, job, experiment.algorithm, stage, seconds)
                # Persist coarse, real execution-stage transitions as they
                # happen; estimator internals remain indeterminate unless the
                # estimator exposes actual iteration progress.
                try:
                    db.commit()
                except Exception:
                    db.rollback()
            try:
                result = train_candidate(
                    frame,
                    target_column=job.target_column or "",
                    # SQLite (used in tests and local development) returns the
                    # enum's persisted string; PostgreSQL may return the Enum.
                    problem_type=getattr(job.problem_type, "value", job.problem_type),
                    algorithm=experiment.algorithm,
                    output_dir=output_dir,
                    candidate_id=experiment.id,
                    preprocessing_enabled=job.preprocessing_enabled,
                    preprocessing_config=job.preprocessing_config,
                    test_size=float(experiment.parameters.get("test_size", 0.2)),
                    random_state=int(experiment.parameters.get("random_state", 42)),
                    stage_callback=record_stage,
                )
            except Exception as error:
                candidate_traceback = traceback.format_exc()
                experiment.status = JobStatus.failed
                experiment.error_message = (f"{_error_text(error)}\n{candidate_traceback}")[:1000]
                job.execution_logs = normalize_json([*(job.execution_logs or []), {
                    "time": _now().isoformat(), "algorithm": experiment.algorithm,
                    "stage": "candidate_failed", "message": _error_text(error),
                    "traceback": candidate_traceback,
                }])
                experiment.metrics = {}
                experiment.model_artifact_path = None
                experiment.preprocessing_artifact_path = None
                training_log_path = output_dir / f"{experiment.id}_training_log.json"
                try:
                    training_log_path.write_text(json.dumps(normalize_json({"algorithm": experiment.algorithm, "status": "failed", "started_at": candidate_started_at.isoformat(), "completed_at": _now().isoformat(), "training_job_id": str(job.id), "error": experiment.error_message}), allow_nan=False))
                    mlflow_started = time.monotonic()
                    logging_warning = finish_run(mlflow_client, mlflow_run, error=experiment.error_message,
                                                 artifact_paths=[str(training_log_path)])
                    _candidate_event(db, job, experiment.algorithm, "mlflow_logging", time.monotonic() - mlflow_started)
                    if logging_warning:
                        job.execution_logs = (job.execution_logs or []) + [{"time": _now().isoformat(), "message": logging_warning}]
                except Exception as tracking_error:
                    job.execution_logs = (job.execution_logs or []) + [{"time": _now().isoformat(), "message": f"Candidate {experiment.algorithm} failed: {experiment.error_message}; MLflow error: {_error_text(tracking_error)}"}]
            else:
                # Once the estimator has trained, the candidate result is
                # authoritative. Auxiliary artifact/MLflow failures are logged
                # but cannot erase valid metrics or stop later algorithms.
                experiment.metrics = normalize_json(result.metrics)
                experiment.parameters = normalize_json(result.parameters)
                experiment.model_artifact_path = result.model_artifact_path
                experiment.preprocessing_artifact_path = result.preprocessing_artifact_path
                experiment.status = JobStatus.completed
                experiment.error_message = None
                ml_params.update(result.parameters)
                try:
                    evaluation_path = output_dir / f"{experiment.id}_evaluation.json"
                    evaluation_path.write_text(json.dumps(normalize_json({"metrics": result.metrics, "parameters": result.parameters}), allow_nan=False))
                    training_log_path = output_dir / f"{experiment.id}_training_log.json"
                    training_log_path.write_text(json.dumps({"algorithm": experiment.algorithm, "status": "completed", "started_at": candidate_started_at.isoformat(), "completed_at": _now().isoformat(), "training_job_id": str(job.id)}))
                    artifact_paths = [result.model_artifact_path, result.preprocessing_artifact_path, str(evaluation_path), str(training_log_path)]
                    mlflow_started = time.monotonic()
                    logging_warning = finish_run(mlflow_client, mlflow_run, metrics=result.metrics,
                                                 artifact_paths=artifact_paths, parameters=result.parameters)
                    _candidate_event(db, job, experiment.algorithm, "mlflow_logging", time.monotonic() - mlflow_started)
                    if logging_warning:
                        job.execution_logs = (job.execution_logs or []) + [{"time": _now().isoformat(), "message": logging_warning}]
                    _candidate_event(db, job, experiment.algorithm, "mlflow_logging_completed")
                except Exception as tracking_error:
                    job.execution_logs = (job.execution_logs or []) + [{"time": _now().isoformat(), "message": f"{experiment.algorithm} trained successfully, but supplementary artifact/MLflow logging failed: {_error_text(tracking_error)}"}]
                    _candidate_event(db, job, experiment.algorithm, "mlflow_logging_failed")
            experiment.completed_at = _now()
            experiment.execution_seconds = round(time.monotonic() - candidate_started_clock, 3)
            # Candidate-level progress may approach completion but must not
            # claim 100% while job finalization/persistence is still running.
            job.progress_percentage = min(99, int(((index + 1) / total) * 100))
            job.elapsed_seconds = round(time.monotonic() - started, 3)
            job.execution_logs = (job.execution_logs or []) + [{"time": _now().isoformat(), "message": f"{experiment.algorithm}: {getattr(experiment.status, 'value', experiment.status)}"}]
            _candidate_event(db, job, experiment.algorithm, "candidate_finished", experiment.execution_seconds)
            try:
                db.commit()
                _candidate_event(db, job, experiment.algorithm, "database_persistence_completed")
                db.commit()
            except Exception as persistence_error:
                # A failed flush leaves this session unusable until rollback.
                # Replace it entirely, persist the candidate failure in an
                # independent transaction, then continue with later candidates.
                failure_trace = traceback.format_exc()
                db.rollback()
                db.close()
                db = database.SessionLocal()
                recovered_job = db.scalar(
                    select(TrainingJob).where(TrainingJob.id == job_id)
                    .options(selectinload(TrainingJob.experiments))
                )
                recovered_candidate = db.get(Experiment, candidate_id)
                if recovered_job is None or recovered_candidate is None:
                    raise persistence_error
                recovered_candidate.status = JobStatus.failed
                recovered_candidate.error_message = (
                    f"Persistence failed: {_error_text(persistence_error)}\n{failure_trace}"
                )[:1000]
                recovered_candidate.metrics = {}
                recovered_candidate.model_artifact_path = None
                recovered_candidate.preprocessing_artifact_path = None
                recovered_candidate.completed_at = _now()
                recovered_candidate.execution_seconds = round(time.monotonic() - candidate_started_clock, 3)
                recovered_job.current_algorithm = None
                recovered_job.progress_percentage = min(99, int(((index + 1) / total) * 100))
                recovered_job.elapsed_seconds = round(time.monotonic() - started, 3)
                _candidate_event(db, recovered_job, recovered_candidate.algorithm, "database_persistence_failed")
                recovered_job.execution_logs[-1]["traceback"] = failure_trace
                _candidate_event(db, recovered_job, recovered_candidate.algorithm, "candidate_finished", recovered_candidate.execution_seconds)
                db.commit()
                job = recovered_job

        completed = [item for item in job.experiments if item.status == JobStatus.completed]
        failed = [item for item in job.experiments if item.status == JobStatus.failed]
        cancelled = job.cancellation_requested
        job.status = JobStatus.cancelled if cancelled else (JobStatus.partially_completed if completed and failed else JobStatus.completed if completed else JobStatus.failed)
        job.current_algorithm = None
        finished_attempts = sum(item.status in (JobStatus.completed, JobStatus.failed) for item in job.experiments)
        terminal_progress = int(100 * finished_attempts / max(total, 1))
        job.progress_percentage = min(99, terminal_progress) if job.status == JobStatus.cancelled else terminal_progress
        job.elapsed_seconds = round(time.monotonic() - started, 3)
        if failed:
            job.error_message = (
                f"{len(failed)} of {len(job.experiments)} candidates failed: "
                + "; ".join(
                    f"{item.algorithm}: {item.error_message or 'training failed'}"
                    for item in failed
                )
            )[:1000]
        else:
            job.error_message = None
        job.completed_at = _now()
        if job.status == JobStatus.cancelled:
            event_type = "retraining_cancelled" if job.job_type == "retraining" else "training_cancelled"
            title = "Retraining cancelled" if job.job_type == "retraining" else "Training cancelled"
            severity = "warning"
        elif job.status == JobStatus.failed:
            event_type = "retraining_failed" if job.job_type == "retraining" else "training_failed"
            title = "Retraining failed" if job.job_type == "retraining" else "Training failed"
            severity = "error"
        else:
            if job.job_type == "retraining":
                event_type = "retraining_partially_completed" if job.status == JobStatus.partially_completed else "retraining_completed"
                title = "Retraining partially completed" if job.status == JobStatus.partially_completed else "Retraining candidates ready"
            else:
                event_type = "training_completed"
                title = "Training completed"
            severity = "warning" if job.status == JobStatus.partially_completed else "success"
        if job.job_type == "retraining" and job.status in (JobStatus.completed, JobStatus.partially_completed):
            source_model = db.get(Model, job.source_model_id) if job.source_model_id else None
            model_name = source_model.name if source_model else "Saved model"
            description = (
                f"{model_name} retraining finished with status {getattr(job.status, 'value', job.status)}. "
                f"{len(completed)} candidate(s) are ready for review. No new model version exists until you explicitly save a candidate."
            )
        else:
            description = f"Job {job.id} finished with status {getattr(job.status, 'value', job.status)}. " \
                          f"{len(completed)} candidate(s) completed; {len(failed)} failed."
        add_event(db, user_id=job.user_id, event_type=event_type, title=title,
                  description=description,
                  status=getattr(job.status, "value", job.status), entity_type="training_job",
                  entity_id=job.id, severity=severity, is_notification=True)
        db.commit()
    except Exception as fatal_error:
        db.rollback()
        try:
            failed_job = db.get(TrainingJob, job_id)
            if failed_job is not None:
                failed_job.status = JobStatus.cancelled if failed_job.cancellation_requested else JobStatus.failed
                failed_job.error_message = _error_text(fatal_error)
                failed_job.completed_at = _now()
                attempted = 0
                for experiment in failed_job.experiments:
                    was_running = experiment.status == JobStatus.running
                    was_pending = experiment.status == JobStatus.pending
                    if was_running or was_pending:
                        experiment.status = JobStatus.cancelled if failed_job.cancellation_requested else JobStatus.failed
                        experiment.error_message = "Cancelled by user" if failed_job.cancellation_requested else f"Training stopped before candidate execution: {_error_text(fatal_error)}"
                        experiment.metrics = {}
                        experiment.completed_at = _now()
                    if was_running or (not was_pending and experiment.status in (JobStatus.completed, JobStatus.failed)):
                        attempted += 1
                failed_job.progress_percentage = int(100 * attempted / max(len(failed_job.experiments), 1))
                failed_job.current_algorithm = None
                failed_job.execution_logs = (failed_job.execution_logs or []) + [{"time": _now().isoformat(), "message": f"Fatal training error: {_error_text(fatal_error)}"}]
                was_cancelled = failed_job.status == JobStatus.cancelled
                if was_cancelled:
                    event_type = "retraining_cancelled" if failed_job.job_type == "retraining" else "training_cancelled"
                    title = "Retraining cancelled" if failed_job.job_type == "retraining" else "Training cancelled"
                else:
                    event_type = "retraining_failed" if failed_job.job_type == "retraining" else "training_failed"
                    title = "Retraining failed" if failed_job.job_type == "retraining" else "Training failed"
                add_event(db, user_id=failed_job.user_id, event_type=event_type, title=title,
                          description=f"Job {'was cancelled' if was_cancelled else 'failed'}: {_error_text(fatal_error)}",
                          status="cancelled" if was_cancelled else "failed",
                          entity_type="training_job", entity_id=failed_job.id,
                          severity="warning" if was_cancelled else "error", is_notification=True)
                db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()


def _worker_command_matches(pid: int, token: str) -> bool:
    """Confirm a persisted PID belongs to the worker for this training job."""
    proc_cmdline = Path(f"/proc/{pid}/cmdline")
    if proc_cmdline.exists():
        try:
            command = proc_cmdline.read_bytes().replace(b"\0", b" ").decode(errors="replace")
            return "app.training_worker" in command and token in command
        except OSError:
            return False
    try:
        result = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True,
                                text=True, timeout=1.0, check=False)
        return result.returncode == 0 and "app.training_worker" in result.stdout and token in result.stdout
    except (OSError, subprocess.TimeoutExpired):
        return False


def _stop_worker(job_id: uuid.UUID, pid: int | None, token: str | None, timeout: float = 1.0) -> bool:
    """Gracefully stop the job's process, escalating only that verified PID."""
    if pid is None or not token:
        return False
    with _worker_processes_lock:
        local = _worker_processes.get(job_id)
    if local and local[1] == token and local[0].pid == pid:
        process = local[0]
        if process.poll() is not None:
            return True
        process.terminate()
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            process.kill()
            try:
                process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                return False
        return True

    # A missing or reused PID cannot be signalled. The old worker is already gone.
    if not _worker_command_matches(pid, token):
        return True
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return True
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _worker_command_matches(pid, token):
            return True
        time.sleep(0.05)
    if _worker_command_matches(pid, token):
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            return True
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _worker_command_matches(pid, token):
            return True
        time.sleep(0.05)
    return not _worker_command_matches(pid, token)


def _finish_cancelled_after_worker_stop(job_id: uuid.UUID) -> None:
    db = database.SessionLocal()
    try:
        job = db.scalar(select(TrainingJob).where(TrainingJob.id == job_id)
                        .options(selectinload(TrainingJob.experiments)).with_for_update())
        if job is None or job.status not in (JobStatus.pending, JobStatus.running, JobStatus.cancelling):
            return
        for candidate in job.experiments:
            if candidate.status not in (JobStatus.pending, JobStatus.running):
                continue
            candidate.status = JobStatus.cancelled
            candidate.error_message = "Cancelled by user"
            candidate.completed_at = _now()
            candidate.metrics = {}
            candidate.model_artifact_path = None
            candidate.preprocessing_artifact_path = None
            if candidate.mlflow_run_id:
                try:
                    from mlflow.tracking import MlflowClient
                    MlflowClient(tracking_uri=settings.mlflow_tracking_uri).set_terminated(
                        candidate.mlflow_run_id, status="KILLED")
                except Exception:
                    pass
            candidate_dir = settings.upload_dir / "models" / str(job.user_id)
            for suffix in (".joblib", "_preprocessing.joblib", "_evaluation.json", "_training_log.json"):
                try:
                    (candidate_dir / f"{candidate.id}{suffix}").unlink(missing_ok=True)
                except OSError:
                    pass
        job.status = JobStatus.cancelled
        job.completed_at = _now()
        job.current_algorithm = None
        job.error_message = None
        job.execution_logs = normalize_json([*(job.execution_logs or []), {
            "time": _now().isoformat(), "stage": "cancellation_confirmed",
            "message": "Training worker stopped; unfinished candidates were marked cancelled.",
        }])
        event_type = "retraining_cancelled" if job.job_type == "retraining" else "training_cancelled"
        add_event(db, user_id=job.user_id, event_type=event_type,
                  title="Retraining cancelled" if job.job_type == "retraining" else "Training cancelled",
                  description=f"Training job {job.id} was cancelled after its worker stopped.",
                  status="cancelled", entity_type="training_job", entity_id=job.id,
                  severity="warning", is_notification=True)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _mark_worker_interrupted(job_id: uuid.UUID, message: str) -> None:
    db = database.SessionLocal()
    try:
        job = db.scalar(select(TrainingJob).where(TrainingJob.id == job_id)
                        .options(selectinload(TrainingJob.experiments)).with_for_update())
        if job is None or job.status not in (JobStatus.pending, JobStatus.running, JobStatus.cancelling):
            return
        if job.status == JobStatus.cancelling or job.cancellation_requested:
            db.rollback()
            _finish_cancelled_after_worker_stop(job_id)
            return
        for candidate in job.experiments:
            if candidate.status in (JobStatus.pending, JobStatus.running):
                candidate.status = JobStatus.failed
                candidate.error_message = message[:1000]
                candidate.completed_at = _now()
                candidate.metrics = {}
                candidate.model_artifact_path = None
                candidate.preprocessing_artifact_path = None
        job.status = JobStatus.failed
        job.error_message = message[:1000]
        job.completed_at = _now()
        job.current_algorithm = None
        attempted = sum(item.status in (JobStatus.completed, JobStatus.failed) for item in job.experiments)
        job.progress_percentage = int(100 * attempted / max(len(job.experiments), 1))
        job.execution_logs = normalize_json([*(job.execution_logs or []), {
            "time": _now().isoformat(), "stage": "worker_interrupted", "message": message[:1000],
        }])
        event_type = "retraining_failed" if job.job_type == "retraining" else "training_failed"
        add_event(db, user_id=job.user_id, event_type=event_type,
                  title="Retraining worker stopped" if job.job_type == "retraining" else "Training worker stopped",
                  description=message[:1000], status="failed", entity_type="training_job",
                  entity_id=job.id, severity="error", is_notification=True)
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def recover_training_workers() -> None:
    """Fail abandoned jobs after an API restart; never restart expensive work implicitly."""
    with database.SessionLocal() as db:
        rows = list(db.scalars(select(TrainingJob).where(
            TrainingJob.status.in_((JobStatus.pending, JobStatus.running, JobStatus.cancelling))
        )))
        active = [(job.id, job.status, job.worker_pid, job.worker_token) for job in rows]
    for job_id, current_status, pid, token in active:
        if pid is not None and token and _worker_command_matches(pid, token):
            continue
        if current_status == JobStatus.cancelling:
            _finish_cancelled_after_worker_stop(job_id)
        else:
            _mark_worker_interrupted(job_id, "Training worker was not running after backend recovery; the job was not restarted.")


def start_training_worker(job_id: uuid.UUID) -> None:
    """Bound worker slots and run each PostgreSQL training job in its own process."""
    if database.engine.dialect.name == "sqlite":
        run_training_job(job_id)
        return
    # Submitting to the bounded launcher keeps waiting jobs off the ASGI
    # threadpool; at most max_training_workers can own child processes.
    _training_launcher.submit(_launch_training_worker, job_id)


def _launch_training_worker(job_id: uuid.UUID) -> None:
    token = uuid.uuid4().hex
    db = database.SessionLocal()
    process = None
    log_file = None
    try:
        job = db.scalar(select(TrainingJob).where(TrainingJob.id == job_id).with_for_update())
        if job is None or job.status != JobStatus.pending or job.cancellation_requested:
            return
        log_dir = settings.upload_dir / "worker_logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        log_file = (log_dir / f"{job_id}.log").open("ab")
        process = subprocess.Popen(
            [sys.executable, "-m", "app.training_worker", "--job-id", str(job_id), "--worker-token", token],
            cwd=Path(__file__).resolve().parents[2], stdin=subprocess.DEVNULL,
            stdout=log_file, stderr=subprocess.STDOUT, close_fds=True, start_new_session=True,
        )
        job.worker_pid = process.pid
        job.worker_token = token
        db.commit()
    except Exception as error:
        db.rollback()
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                process.kill()
        failed = db.get(TrainingJob, job_id)
        if failed and failed.status in (JobStatus.pending, JobStatus.running):
            failed.status = JobStatus.failed
            failed.error_message = f"Could not start isolated training worker: {_error_text(error)}"
            failed.completed_at = _now()
            for candidate in failed.experiments:
                if candidate.status == JobStatus.pending:
                    candidate.status = JobStatus.failed
                    candidate.error_message = failed.error_message
                    candidate.completed_at = _now()
            db.commit()
        return
    finally:
        db.close()
        if log_file is not None:
            log_file.close()
    if process is None:
        return
    with _worker_processes_lock:
        _worker_processes[job_id] = (process, token)
    try:
        process.wait()
        _mark_worker_interrupted(
            job_id,
            f"Training worker exited before persisting a terminal job result (exit code {process.returncode}).",
        )
    finally:
        with _worker_processes_lock:
            _worker_processes.pop(job_id, None)


@router.get("/algorithms")
def list_algorithms() -> dict[str, list[str]]:
    return {
        "classification": algorithms_for("classification"),
        "regression": algorithms_for("regression"),
    }


@router.post("/jobs", response_model=TrainingJobRead, status_code=status.HTTP_201_CREATED)
def create_training_job(
    payload: TrainingJobCreate,
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    db: DbSession,
) -> TrainingJob:
    _lock_user_and_reject_active_job(db, user.id)
    dataset = get_owned_dataset(db, user.id, payload.dataset_id)

    if payload.version_id is not None:
        version = get_owned_version_for_dataset(
            db, user.id, payload.dataset_id, payload.version_id
        )
        columns = _column_names(version.columns)
    else:
        columns = _column_names(dataset.columns)

    if payload.target_column not in columns:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Target column '{payload.target_column}' was not found in the selected dataset",
        )

    available = algorithms_for(payload.problem_type)
    unsupported = [name for name in payload.algorithms if name not in available]
    if unsupported:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported algorithms for {payload.problem_type}: {', '.join(unsupported)}",
        )
    algorithms = list(dict.fromkeys(payload.algorithms))

    preprocessing_config = dict(payload.preprocessing_config or {})
    job = TrainingJob(
        user_id=user.id,
        dataset_id=dataset.id,
        source_version_id=payload.version_id,
        target_column=payload.target_column,
        problem_type=ProblemType(payload.problem_type),
        preprocessing_enabled=payload.preprocessing_enabled,
        preprocessing_config=preprocessing_config,
        algorithms=algorithms,
        status=JobStatus.pending,
    )
    db.add(job)
    db.flush()

    for algorithm in algorithms:
        db.add(
            Experiment(
                job_id=job.id,
                algorithm=algorithm,
                parameters={
                    "test_size": payload.test_size,
                    "random_state": payload.random_state,
                    "preprocessing_enabled": payload.preprocessing_enabled,
                    "preprocessing_config": preprocessing_config,
                    "target_column": payload.target_column,
                },
                status=JobStatus.pending,
            )
        )
    add_event(db, user_id=user.id, event_type="training_queued", title="Training job queued",
              description=f"Initial training job {job.id} was queued with {len(algorithms)} candidate(s).",
              status="pending", entity_type="training_job", entity_id=job.id)
    db.commit()

    job = _get_owned_job(db, user.id, job.id)
    background_tasks.add_task(start_training_worker, job.id)
    return job


@router.post("/models/{model_id}/retrain", response_model=TrainingJobRead, status_code=status.HTTP_201_CREATED)
def retrain_saved_model(
    model_id: uuid.UUID,
    payload: RetrainingRequest,
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    db: DbSession,
) -> TrainingJob:
    """Create an operational retraining job from a saved model's source/config."""
    _lock_user_and_reject_active_job(db, user.id)
    model = db.scalar(select(Model).where(Model.id == model_id, Model.user_id == user.id)
                      .options(selectinload(Model.versions)))
    if model is None:
        raise HTTPException(status_code=404, detail="Model not found")
    if not model.versions:
        raise HTTPException(status_code=409, detail="Model has no saved version to retrain")
    latest: ModelVersion = model.versions[0]
    original_experiment = db.get(Experiment, latest.experiment_id)
    previous_job = db.get(TrainingJob, original_experiment.job_id) if original_experiment else None
    if previous_job is None or previous_job.user_id != user.id or previous_job.dataset_id != model.source_dataset_id:
        raise HTTPException(status_code=409, detail="The saved model's source training configuration is unavailable")
    dataset = db.scalar(select(Dataset).where(Dataset.id == model.source_dataset_id, Dataset.user_id == user.id))
    if dataset is None:
        raise HTTPException(status_code=404, detail="Source dataset not found")

    params = latest.training_parameters or {}
    target_column = params.get("target_column") or previous_job.target_column
    if not target_column:
        raise HTTPException(status_code=409, detail="The saved model does not contain a target column")
    if previous_job.source_version_id is not None:
        source_version = db.scalar(select(PreprocessedDataset).where(
            PreprocessedDataset.id == previous_job.source_version_id,
            PreprocessedDataset.user_id == user.id,
            PreprocessedDataset.source_dataset_id == dataset.id,
        ))
        if source_version is None:
            raise HTTPException(status_code=409, detail="The processed source version used by this model is unavailable")
        source_columns = _column_names(source_version.columns)
    else:
        source_columns = _column_names(dataset.columns)
    if target_column not in source_columns:
        raise HTTPException(status_code=409, detail="The saved target column is missing from its source data")

    problem_type = getattr(model.problem_type, "value", model.problem_type)
    available = algorithms_for(problem_type)
    unsupported = [item for item in payload.algorithms if item not in available]
    if unsupported:
        raise HTTPException(status_code=422, detail=f"Unsupported algorithms for {problem_type}: {', '.join(unsupported)}")
    algorithms = list(dict.fromkeys(payload.algorithms))
    preprocessing_enabled = (payload.preprocessing_enabled if payload.preprocessing_enabled is not None
                             else previous_job.preprocessing_enabled)
    preprocessing_config = dict(payload.preprocessing_config if payload.preprocessing_config is not None
                                else previous_job.preprocessing_config or {})
    test_size = payload.test_size if payload.test_size is not None else float(params.get("test_size", 0.2))
    random_state = payload.random_state if payload.random_state is not None else int(params.get("random_state", 42))

    job = TrainingJob(
        user_id=user.id,
        dataset_id=dataset.id,
        source_version_id=previous_job.source_version_id,
        source_model_id=model.id,
        job_type="retraining",
        target_column=target_column,
        problem_type=model.problem_type,
        preprocessing_enabled=preprocessing_enabled,
        preprocessing_config=preprocessing_config,
        algorithms=algorithms,
        status=JobStatus.pending,
    )
    db.add(job)
    db.flush()
    for algorithm in algorithms:
        db.add(Experiment(
            job_id=job.id,
            algorithm=algorithm,
            parameters={"test_size": test_size, "random_state": random_state,
                        "preprocessing_enabled": preprocessing_enabled,
                        "preprocessing_config": preprocessing_config,
                        "target_column": target_column, "source_model_id": str(model.id)},
            status=JobStatus.pending,
        ))
    add_event(db, user_id=user.id, event_type="retraining_queued", title="Retraining job queued",
              description=f"Retraining job {job.id} was queued for model {model.name} with {len(algorithms)} candidate(s).",
              status="pending", entity_type="training_job", entity_id=job.id)
    db.commit()
    job = _get_owned_job(db, user.id, job.id)
    background_tasks.add_task(start_training_worker, job.id)
    return job


@router.get("/jobs", response_model=TrainingJobList)
def list_training_jobs(user: CurrentUser, db: DbSession) -> TrainingJobList:
    jobs = list(
        db.scalars(
            select(TrainingJob)
            .where(TrainingJob.user_id == user.id)
            .options(selectinload(TrainingJob.experiments))
            .order_by(TrainingJob.created_at.desc())
        )
    )
    return TrainingJobList(items=jobs, count=len(jobs))


@router.get("/jobs/{job_id}", response_model=TrainingJobRead)
def get_training_job(job_id: uuid.UUID, user: CurrentUser, db: DbSession) -> TrainingJob:
    return _get_owned_job(db, user.id, job_id)


@router.get("/jobs/{job_id}/comparison")
def compare_training_candidates(job_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    job = _get_owned_job(db, user.id, job_id)
    successful = [item for item in job.experiments if item.status == JobStatus.completed]
    key = "f1" if getattr(job.problem_type, "value", job.problem_type) == "classification" else "rmse"
    scored = [item for item in successful if isinstance((item.metrics or {}).get(key), (int, float))]
    if scored:
        best = (max if key == "f1" else min)(scored, key=lambda item: item.metrics[key])
    else:
        best = None
    return {"job_id": str(job.id), "primary_metric": key, "direction": "maximize" if key == "f1" else "minimize", "recommended_candidate_id": str(best.id) if best else None, "candidates": [{"id": str(item.id), "algorithm": item.algorithm, "status": item.status.value if hasattr(item.status, "value") else item.status, "metrics": item.metrics, "error_message": item.error_message} for item in job.experiments]}


def _mlflow_candidate_details(experiment: Experiment) -> dict[str, Any]:
    base = {"candidate_id": str(experiment.id), "run_id": experiment.mlflow_run_id,
            "experiment_id": experiment.mlflow_experiment_id}
    if not experiment.mlflow_run_id:
        return {**base, "available": False, "message": "MLflow run was not created"}
    try:
        from mlflow.tracking import MlflowClient
        client = MlflowClient(tracking_uri=settings.mlflow_tracking_uri)
        run = client.get_run(experiment.mlflow_run_id)
        artifacts = [item.path for item in client.list_artifacts(experiment.mlflow_run_id)]
        return {**base, "available": True, "status": run.info.status,
                "params": run.data.params, "metrics": run.data.metrics,
                "tags": {k: v for k, v in run.data.tags.items() if k not in ("user_id",)},
                "artifacts": artifacts}
    except Exception as error:
        return {**base, "available": False, "message": f"MLflow details unavailable: {error}"[:500]}


@router.get("/jobs/{job_id}/mlflow")
def get_job_mlflow_runs(job_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    job = _get_owned_job(db, user.id, job_id)
    return {"job_id": str(job.id), "runs": [_mlflow_candidate_details(item) for item in job.experiments]}


@router.get("/candidates/{candidate_id}/mlflow")
def get_candidate_mlflow_run(candidate_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    candidate = db.scalar(select(Experiment).join(TrainingJob).where(
        Experiment.id == candidate_id, TrainingJob.user_id == user.id))
    if candidate is None:
        raise HTTPException(status_code=404, detail="Training candidate not found")
    return _mlflow_candidate_details(candidate)


@router.post("/jobs/{job_id}/cancel", response_model=TrainingJobRead)
def cancel_training_job(job_id: uuid.UUID, user: CurrentUser, db: DbSession) -> TrainingJob:
    job = db.scalar(
        select(TrainingJob)
        .where(TrainingJob.id == job_id, TrainingJob.user_id == user.id)
        .options(selectinload(TrainingJob.experiments))
        .with_for_update()
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Training job not found")
    if job.status == JobStatus.cancelled:
        return job
    if job.status == JobStatus.cancelling:
        worker_pid, worker_token = job.worker_pid, job.worker_token
        db.rollback()
        if worker_pid is not None and _stop_worker(job.id, worker_pid, worker_token):
            _finish_cancelled_after_worker_stop(job.id)
            db.expire_all()
            return _get_owned_job(db, user.id, job.id)
        return job
    if job.status not in (JobStatus.pending, JobStatus.running):
        raise HTTPException(status_code=409, detail=f"Cannot cancel a {getattr(job.status, 'value', job.status)} job")
    job.cancellation_requested = True
    spawned_worker = job.worker_pid is not None
    if job.status == JobStatus.pending and not spawned_worker:
        job_type = "retraining" if job.job_type == "retraining" else "training"
        job.status = JobStatus.cancelled
        job.completed_at = _now()
        job.progress_percentage = 0
        job.current_algorithm = None
        for candidate in job.experiments:
            candidate.status = JobStatus.cancelled
            candidate.error_message = "Cancelled before execution"
            candidate.completed_at = _now()
        add_event(db, user_id=job.user_id, event_type=f"{job_type}_cancelled",
                  title="Retraining cancelled" if job_type == "retraining" else "Training cancelled",
                  description=f"{job_type.title()} job {job.id} was cancelled before execution.",
                  status="cancelled", entity_type="training_job", entity_id=job.id,
                  severity="warning", is_notification=True)
    else:
        # Keep the job active until its worker confirms that execution stopped.
        job.status = JobStatus.cancelling
        job.error_message = None
        job.execution_logs = normalize_json([*(job.execution_logs or []), {
            "time": _now().isoformat(), "stage": "cancellation_requested",
            "message": "Cancellation requested; waiting for the training worker to stop.",
        }])
    worker_pid, worker_token = job.worker_pid, job.worker_token
    db.commit()
    if spawned_worker and _stop_worker(job.id, worker_pid, worker_token):
        _finish_cancelled_after_worker_stop(job.id)
        db.expire_all()
    return _get_owned_job(db, user.id, job.id)
