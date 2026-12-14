"""Initial training job endpoints and the background training runner."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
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
from app.models import (
    Dataset,
    Experiment,
    JobStatus,
    PreprocessedDataset,
    ProblemType,
    TrainingJob,
)
from app.schemas import TrainingJobCreate, TrainingJobList, TrainingJobRead
from ml_engine.training.engine import TrainingError, algorithms_for, train_candidate

router = APIRouter(prefix="/training", tags=["training"])


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _error_text(error: Exception) -> str:
    message = str(error).strip() or error.__class__.__name__
    return message[:1000]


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
        )
        if job is None:
            return

        job.status = JobStatus.running
        job.started_at = _now()
        job.error_message = None
        db.commit()

        try:
            frame = _load_job_frame(db, job)
        except Exception as error:
            message = _error_text(error)
            for experiment in job.experiments:
                experiment.status = JobStatus.failed
                experiment.error_message = message
                experiment.completed_at = _now()
            job.status = JobStatus.failed
            job.error_message = message
            job.completed_at = _now()
            db.commit()
            return

        output_dir = settings.upload_dir / "models" / str(job.user_id)
        for experiment in job.experiments:
            experiment.status = JobStatus.running
            db.commit()
            try:
                result = train_candidate(
                    frame,
                    target_column=job.target_column or "",
                    problem_type=job.problem_type.value,
                    algorithm=experiment.algorithm,
                    output_dir=output_dir,
                    candidate_id=experiment.id,
                    preprocessing_enabled=job.preprocessing_enabled,
                    preprocessing_config=job.preprocessing_config,
                    test_size=float(experiment.parameters.get("test_size", 0.2)),
                    random_state=int(experiment.parameters.get("random_state", 42)),
                )
                experiment.metrics = result.metrics
                experiment.parameters = result.parameters
                experiment.model_artifact_path = result.model_artifact_path
                experiment.preprocessing_artifact_path = result.preprocessing_artifact_path
                experiment.status = JobStatus.completed
                experiment.error_message = None
            except Exception as error:
                experiment.status = JobStatus.failed
                experiment.error_message = _error_text(error)
            experiment.completed_at = _now()
            db.commit()

        completed = [item for item in job.experiments if item.status == JobStatus.completed]
        failed = [item for item in job.experiments if item.status == JobStatus.failed]
        job.status = JobStatus.completed if completed else JobStatus.failed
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
        db.commit()
    except Exception:
        db.rollback()
        try:
            failed_job = db.get(TrainingJob, job_id)
            if failed_job is not None:
                failed_job.status = JobStatus.failed
                failed_job.error_message = "Training stopped unexpectedly"
                failed_job.completed_at = _now()
                for experiment in failed_job.experiments:
                    if experiment.status in (JobStatus.pending, JobStatus.running):
                        experiment.status = JobStatus.failed
                        experiment.error_message = "Training stopped unexpectedly"
                        experiment.completed_at = _now()
                db.commit()
        except Exception:
            db.rollback()
    finally:
        db.close()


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
    db.commit()

    job = _get_owned_job(db, user.id, job.id)
    background_tasks.add_task(run_training_job, job.id)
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
