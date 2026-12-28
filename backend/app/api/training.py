"""Initial training job endpoints and the background training runner."""

from __future__ import annotations

import json
import joblib
import numpy as np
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
from types import SimpleNamespace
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
from app.schemas import RetrainingCompatibilityRead, RetrainingRequest, TrainingJobCreate, TrainingJobList, TrainingJobRead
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


def _artifact_feature_columns(version: ModelVersion, user_id: uuid.UUID) -> list[str]:
    artifact = Path(version.model_artifact_path).resolve()
    root = (Path(settings.upload_dir) / "models" / str(user_id)).resolve()
    if root not in artifact.parents or not artifact.is_file():
        return []
    try:
        pipeline = joblib.load(artifact)
        columns = getattr(pipeline, "feature_names_in_", [])
        return [str(column) for column in columns]
    except Exception:
        return []


def _retraining_source(db, user_id: uuid.UUID, model: Model) -> tuple[ModelVersion, TrainingJob | SimpleNamespace, dict[str, Any], str, list[str], dict[str, str], list[str]]:
    if not model.versions:
        raise HTTPException(status_code=409, detail="Model has no saved version to retrain")
    latest = model.versions[0]
    experiment = db.get(Experiment, latest.experiment_id)
    previous_job = db.get(TrainingJob, experiment.job_id) if experiment else None
    params = latest.training_parameters or {}
    recovery_warnings: list[str] = []
    if previous_job is not None and previous_job.user_id != user_id:
        raise HTTPException(
            status_code=409,
            detail=(f"Saved version v{latest.version_number} links to a training job owned by another account. "
                    "Its source configuration cannot be recovered safely."),
        )
    if previous_job is not None and previous_job.source_model_id is not None and previous_job.source_model_id != model.id:
        linked_model = db.scalar(select(Model).where(Model.id == previous_job.source_model_id))
        if linked_model is None or linked_model.user_id != user_id:
            raise HTTPException(
                status_code=409,
                detail=(f"Saved version v{latest.version_number} references unavailable model lineage. "
                        "Restore the owned source model record or save a fresh candidate under this model."),
            )
        recovery_warnings.append(
            f"Recovered this version's saved training configuration. Its legacy job points to a different owned model; "
            "new candidates will be linked to this saved model ID."
        )

    target_column = params.get("target_column") or (previous_job.target_column if previous_job else None)
    if not target_column:
        job_state = "missing" if previous_job is None else "does not contain a target column"
        raise HTTPException(
            status_code=409,
            detail=(f"Cannot retrain saved model version v{latest.version_number}: its linked training job is {job_state} "
                    "and saved version metadata has no target_column. Restore that job's target configuration or train "
                    "a new candidate from Pipeline and save it as a separate model."),
        )

    stored_dataset_id = params.get("dataset_id")
    if isinstance(stored_dataset_id, str):
        try:
            stored_dataset_id = uuid.UUID(stored_dataset_id)
        except ValueError:
            stored_dataset_id = None
    dataset_id = previous_job.dataset_id if previous_job is not None else (stored_dataset_id or model.source_dataset_id)
    source_dataset = db.scalar(select(Dataset).where(Dataset.id == dataset_id, Dataset.user_id == user_id))
    if source_dataset is None:
        raise HTTPException(
            status_code=409,
            detail=(f"Cannot recover the source dataset for saved model version v{latest.version_number}. "
                    "The recorded dataset is unavailable to this account; choose another owned compatible dataset "
                    "after restoring its target and feature metadata."),
        )

    feature_columns = params.get("feature_columns")
    if not isinstance(feature_columns, list) or not feature_columns or not all(isinstance(item, str) for item in feature_columns):
        feature_columns = _artifact_feature_columns(latest, user_id)
        if feature_columns:
            recovery_warnings.append(
                f"Recovered the ordered feature schema for version v{latest.version_number} from its saved model artifact."
            )
        elif previous_job is not None:
            try:
                source_frame = _load_job_frame(db, previous_job)
                training_rows = source_frame.dropna(subset=[target_column]).copy()
                if previous_job.preprocessing_enabled and (previous_job.preprocessing_config or {}).get("remove_duplicates"):
                    training_rows = training_rows.drop_duplicates()
                source_features = training_rows.drop(columns=[target_column])
                source_features = source_features.replace([np.inf, -np.inf], np.nan)
                source_features = source_features.loc[:, ~source_features.isna().all(axis=0)]
                source_features = source_features.loc[:, source_features.nunique(dropna=True) > 1]
                feature_columns = [str(column) for column in source_features.columns]
                recovery_warnings.append(
                    f"Recovered the ordered feature schema for version v{latest.version_number} by reapplying the original "
                    "feature filtering to the exact source data recorded by its training job."
                )
            except Exception as error:
                raise HTTPException(
                    status_code=409,
                    detail=(f"Cannot recover feature columns for saved model version v{latest.version_number}: "
                            f"the artifact has no feature names and its exact source data could not be loaded ({_error_text(error)})."),
                ) from error
        else:
            raise HTTPException(
                status_code=409,
                detail=(f"Cannot recover feature columns for saved model version v{latest.version_number}: "
                        "the saved metadata and artifact do not contain the ordered feature schema, and its historical training job is missing. "
                        "Restore the training job or start a fresh Pipeline experiment."),
            )
    if not feature_columns:
        raise HTTPException(
            status_code=409,
            detail=(f"Cannot recover feature columns for saved model version v{latest.version_number}: "
                    "the saved metadata, model artifact, and owned source dataset do not provide a feature schema."),
        )

    numeric = set(params.get("numeric_features") or [])
    categorical = set(params.get("categorical_features") or [])
    if not numeric and not categorical:
        for column in source_dataset.columns or []:
            name = column.get("name")
            dtype = str(column.get("data_type", "")).lower()
            if name in feature_columns:
                (numeric if any(token in dtype for token in ("int", "float", "double", "decimal")) else categorical).add(name)
    feature_types = {
        column: "numeric" if column in numeric else "categorical"
        for column in feature_columns
    }
    if previous_job is None:
        previous_job = SimpleNamespace(
            user_id=user_id,
            dataset_id=dataset_id,
            source_version_id=None,
            target_column=target_column,
            preprocessing_enabled=bool(params.get("preprocessing_enabled", False)),
            preprocessing_config=dict(params.get("preprocessing_config") or {}),
            historical_job_missing=True,
        )
        recovery_warnings.append(
            f"Recovered retraining configuration for version v{latest.version_number} from saved version metadata. "
            "Its historical job record is missing, so the selected source dataset will be loaded without a historical processed-file reference."
        )
    problem_type = getattr(model.problem_type, "value", model.problem_type)
    if latest.algorithm not in algorithms_for(problem_type):
        raise HTTPException(status_code=409, detail="The saved model algorithm is unavailable for its task type")
    return latest, previous_job, params, target_column, feature_columns, feature_types, recovery_warnings


def _assess_retraining_dataset(
    db,
    user_id: uuid.UUID,
    model: Model,
    dataset: Dataset,
    preprocessing_mode: str,
    preprocessing_config_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    latest, previous_job, params, target_column, required, feature_types, recovery_warnings = _retraining_source(db, user_id, model)
    if preprocessing_mode == "configure":
        preprocessing_enabled = True
        saved_config = dict(preprocessing_config_override or {"impute_missing": True, "remove_duplicates": False})
    else:
        preprocessing_enabled = bool(params.get("preprocessing_enabled", previous_job.preprocessing_enabled))
        saved_config = dict(params.get("preprocessing_config") or previous_job.preprocessing_config or {})
    dataset_version_id = None
    if preprocessing_mode == "reuse_saved" and dataset.id == previous_job.dataset_id and previous_job.source_version_id:
        source_version = db.scalar(select(PreprocessedDataset).where(
            PreprocessedDataset.id == previous_job.source_version_id,
            PreprocessedDataset.user_id == user_id,
            PreprocessedDataset.source_dataset_id == dataset.id,
        ))
        if source_version is None:
            raise HTTPException(status_code=409, detail="The processed source version used by this model is unavailable")
        dataset_version_id = source_version.id
        frame = read_frame(settings.upload_dir / source_version.storage_key)
    else:
        frame = read_frame(dataset_path(dataset))

    errors: list[str] = []
    warnings: list[str] = list(recovery_warnings)
    if getattr(previous_job, "historical_job_missing", False):
        if preprocessing_mode == "reuse_saved" and not (
            "preprocessing_enabled" in params and "preprocessing_config" in params
        ):
            errors.append(
                "The historical training job is missing and its saved preprocessing settings cannot be recovered. "
                "Choose Configure for selected dataset to provide new preprocessing settings."
            )
        elif preprocessing_mode == "configure":
            warnings.append("The historical preprocessing settings are unavailable; this candidate will use the new configuration shown here.")
    columns = [str(column) for column in frame.columns]
    missing = [column for column in required if column not in frame.columns]
    additional = [column for column in columns if column != target_column and column not in required]
    if target_column not in frame.columns:
        errors.append(f"Target column '{target_column}' is missing from {dataset.name}.")
    if missing:
        errors.append("Required model feature columns are missing: " + ", ".join(missing) + ".")
    if additional:
        warnings.append(
            f"{len(additional)} additional column(s) will be excluded to preserve the saved model's feature order: "
            + ", ".join(additional[:8]) + ("…" if len(additional) > 8 else "") + "."
        )
    if len(frame.index) < 5:
        errors.append("At least 5 rows are required to create training and evaluation splits.")

    if target_column in frame.columns:
        target = frame[target_column]
        if target.isna().all():
            errors.append(f"Target column '{target_column}' has no usable values.")
        elif model.problem_type == ProblemType.regression:
            numeric_target = pd.to_numeric(target, errors="coerce")
            invalid = target.notna() & numeric_target.isna()
            if invalid.any():
                errors.append(f"Regression target '{target_column}' contains non-numeric values.")
            elif numeric_target.notna().sum() < 5:
                errors.append("Fewer than 5 numeric target values are available for regression.")
            if target.isna().any():
                warnings.append(f"{int(target.isna().sum())} rows with a missing target will be excluded.")
        elif target.dropna().nunique() < 2:
            errors.append("Classification requires at least two distinct target classes.")
        else:
            saved_labels = params.get("class_labels")
            current_labels = [str(item) for item in target.dropna().unique()]
            if isinstance(saved_labels, list) and {str(item) for item in saved_labels} != set(current_labels):
                warnings.append("Classification target labels differ from the saved version; the label mapping will be refit on this dataset.")
            if target.isna().any():
                warnings.append(f"{int(target.isna().sum())} rows with a missing target will be excluded.")

    if not missing:
        for column in required:
            values = frame[column]
            if values.isna().all():
                errors.append(f"Required feature '{column}' has no usable values.")
                continue
            expected = feature_types.get(column)
            if expected == "numeric":
                converted = pd.to_numeric(values, errors="coerce")
                invalid = values.notna() & converted.isna()
                if invalid.any():
                    errors.append(f"Numerical feature '{column}' contains values that cannot be converted to numbers.")
                elif not pd.api.types.is_numeric_dtype(values.dtype):
                    warnings.append(f"Feature '{column}' will be converted to numeric values before training.")
            elif expected == "categorical" and pd.api.types.is_numeric_dtype(values.dtype):
                warnings.append(f"Categorical feature '{column}' is numeric in this dataset and will be treated as category labels.")

            if values.isna().any():
                imputation_enabled = (not preprocessing_enabled or bool(saved_config.get("impute_missing", True)))
                if not imputation_enabled:
                    warnings.append(
                        f"Feature '{column}' has {int(values.isna().sum())} missing values; the saved setting would exclude incomplete rows. "
                        "You can configure imputation before starting."
                    )

    if not errors and required:
        saved_categories = params.get("categorical_values") or {}
        for column in required:
            known = set(str(item) for item in saved_categories.get(column, []))
            actual = set(str(item) for item in frame[column].dropna().unique())
            if known and actual - known:
                warnings.append(
                    f"Feature '{column}' has new category values. Its encoder will be refit using the selected dataset's training split."
                )

    status_value = "incompatible" if errors else "compatible_with_changes" if warnings else "compatible"
    return {
        "model_id": model.id,
        "source_version_id": latest.id,
        "algorithm": latest.algorithm,
        "problem_type": getattr(model.problem_type, "value", model.problem_type),
        "target_column": target_column,
        "dataset_id": dataset.id,
        "dataset_version_id": dataset_version_id,
        "dataset_name": dataset.name,
        "row_count": len(frame.index),
        "column_count": len(frame.columns),
        "status": status_value,
        "required_features": required,
        "missing_features": missing,
        "additional_features": additional,
        "errors": errors,
        "warnings": warnings,
        "preprocessing_config": saved_config,
        "preprocessing_enabled": preprocessing_enabled,
    }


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
                    feature_columns=experiment.parameters.get("feature_columns"),
                    feature_types=experiment.parameters.get("feature_types"),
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
                dataset_record = db.get(Dataset, job.dataset_id)
                version_parameters = {
                    **result.parameters,
                    "dataset_id": str(job.dataset_id),
                    "dataset_name": dataset_record.name if dataset_record else "Dataset unavailable",
                    "source_model_id": str(job.source_model_id) if job.source_model_id else None,
                    "source_model_version_id": (experiment.parameters or {}).get("source_model_version_id"),
                    "preprocessing_mode": (experiment.parameters or {}).get("preprocessing_mode", "initial"),
                }
                experiment.metrics = normalize_json(result.metrics)
                experiment.parameters = normalize_json(version_parameters)
                experiment.model_artifact_path = result.model_artifact_path
                experiment.preprocessing_artifact_path = result.preprocessing_artifact_path
                experiment.status = JobStatus.completed
                experiment.error_message = None
                ml_params.update(version_parameters)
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


@router.get("/models/{model_id}/retrain/compatibility", response_model=RetrainingCompatibilityRead)
def check_retraining_compatibility(
    model_id: uuid.UUID,
    dataset_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    preprocessing_mode: str = "reuse_saved",
) -> dict[str, Any]:
    if preprocessing_mode not in {"reuse_saved", "configure"}:
        raise HTTPException(status_code=422, detail="Unsupported preprocessing mode")
    model = db.scalar(select(Model).where(Model.id == model_id, Model.user_id == user.id)
                      .options(selectinload(Model.versions)))
    if model is None:
        raise HTTPException(status_code=404, detail="Model not found")
    dataset = db.scalar(select(Dataset).where(Dataset.id == dataset_id, Dataset.user_id == user.id))
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset not found")
    return _assess_retraining_dataset(db, user.id, model, dataset, preprocessing_mode)


@router.post("/models/{model_id}/retrain", response_model=TrainingJobRead, status_code=status.HTTP_201_CREATED)
def retrain_saved_model(
    model_id: uuid.UUID,
    payload: RetrainingRequest,
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    db: DbSession,
) -> TrainingJob:
    """Create an independent retraining job for a selected owned dataset."""
    model = db.scalar(select(Model).where(Model.id == model_id, Model.user_id == user.id)
                      .options(selectinload(Model.versions)).with_for_update())
    if model is None:
        raise HTTPException(status_code=404, detail="Model not found")
    latest, previous_job, params, target_column, feature_columns, feature_types, _ = _retraining_source(db, user.id, model)
    if payload.algorithms != [latest.algorithm]:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Retraining is locked to the saved model algorithm: {latest.algorithm}",
        )
    dataset_id = payload.dataset_id or previous_job.dataset_id
    dataset = db.scalar(select(Dataset).where(Dataset.id == dataset_id, Dataset.user_id == user.id))
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset not found")
    preprocessing_mode = payload.preprocessing_mode or "reuse_saved"
    if preprocessing_mode not in {"reuse_saved", "configure"}:
        raise HTTPException(status_code=422, detail="Unsupported preprocessing mode")
    assessment = _assess_retraining_dataset(
        db, user.id, model, dataset, preprocessing_mode,
        payload.preprocessing_config if preprocessing_mode == "configure" else None,
    )
    if assessment["status"] == "incompatible":
        raise HTTPException(status_code=422, detail={
            "message": "The selected dataset is incompatible with this saved model.",
            "errors": assessment["errors"],
        })
    _lock_user_and_reject_active_job(db, user.id)
    algorithms = [latest.algorithm]
    if preprocessing_mode == "configure":
        preprocessing_enabled = True
        preprocessing_config = dict(payload.preprocessing_config or {})
    else:
        preprocessing_enabled = bool(params.get("preprocessing_enabled", previous_job.preprocessing_enabled))
        preprocessing_config = dict(params.get("preprocessing_config") or previous_job.preprocessing_config or {})
    test_size = payload.test_size if payload.test_size is not None else float(params.get("test_size", 0.2))
    random_state = payload.random_state if payload.random_state is not None else int(params.get("random_state", 42))

    job = TrainingJob(
        user_id=user.id,
        dataset_id=dataset.id,
        source_version_id=assessment["dataset_version_id"],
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
                        "target_column": target_column, "source_model_id": str(model.id),
                        "source_model_version_id": str(latest.id),
                        "feature_columns": feature_columns,
                        "feature_types": feature_types,
                        "dataset_id": str(dataset.id), "dataset_name": dataset.name,
                        "preprocessing_mode": preprocessing_mode},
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
