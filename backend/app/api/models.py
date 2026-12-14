"""Saved model collection endpoints.

Only completed training candidates may be saved, and saving is always an
explicit user action. Existing model versions are never overwritten.
"""

from __future__ import annotations

import uuid
from pathlib import Path

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.api.dependencies import CurrentUser, DbSession
from app.models import (
    Dataset,
    Experiment,
    JobStatus,
    Model,
    ModelVersion,
    TrainingJob,
)
from app.schemas import ModelList, ModelRead, SaveModelRequest

router = APIRouter(prefix="/models", tags=["models"])


def _owned_experiment(db, user_id: uuid.UUID, experiment_id: uuid.UUID) -> Experiment:
    experiment = db.scalar(
        select(Experiment)
        .join(TrainingJob, Experiment.job_id == TrainingJob.id)
        .where(Experiment.id == experiment_id, TrainingJob.user_id == user_id)
    )
    if experiment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Training candidate not found")
    return experiment


def _owned_model(db, user_id: uuid.UUID, model_id: uuid.UUID) -> Model:
    model = db.scalar(
        select(Model)
        .where(Model.id == model_id, Model.user_id == user_id)
        .options(selectinload(Model.versions))
    )
    if model is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    return model


@router.post("", response_model=ModelRead, status_code=status.HTTP_201_CREATED)
def save_model(payload: SaveModelRequest, user: CurrentUser, db: DbSession) -> Model:
    experiment = _owned_experiment(db, user.id, payload.experiment_id)
    if experiment.status != JobStatus.completed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only successfully completed training candidates can be saved",
        )
    if not experiment.model_artifact_path or not Path(experiment.model_artifact_path).is_file():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The trained model artifact is unavailable",
        )
    already_saved = db.scalar(
        select(ModelVersion).where(ModelVersion.experiment_id == experiment.id)
    )
    if already_saved is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This training candidate has already been saved",
        )

    job = db.get(TrainingJob, experiment.job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Training job not found")
    dataset = db.scalar(
        select(Dataset).where(Dataset.id == job.dataset_id, Dataset.user_id == user.id)
    )
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Source dataset not found")

    if payload.model_id is not None:
        model = _owned_model(db, user.id, payload.model_id)
        if model.problem_type != job.problem_type or model.source_dataset_id != dataset.id:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="The candidate does not match this model's problem type or source dataset",
            )
    else:
        name = (payload.name or "").strip() or f"{experiment.algorithm} · {dataset.name}"
        model = Model(
            user_id=user.id,
            name=name[:255],
            problem_type=job.problem_type,
            source_dataset_id=dataset.id,
        )
        db.add(model)
        db.flush()

    highest_version = db.scalar(
        select(func.max(ModelVersion.version_number)).where(ModelVersion.model_id == model.id)
    )
    version = ModelVersion(
        model_id=model.id,
        version_number=int(highest_version or 0) + 1,
        experiment_id=experiment.id,
        algorithm=experiment.algorithm,
        metrics=experiment.metrics or {},
        model_artifact_path=experiment.model_artifact_path,
        preprocessing_artifact_path=experiment.preprocessing_artifact_path,
        training_parameters=experiment.parameters or {},
    )
    db.add(version)
    db.commit()
    db.refresh(model)
    return _owned_model(db, user.id, model.id)


@router.get("", response_model=ModelList)
def list_models(user: CurrentUser, db: DbSession) -> ModelList:
    models = list(
        db.scalars(
            select(Model)
            .where(Model.user_id == user.id)
            .options(selectinload(Model.versions))
            .order_by(Model.created_at.desc())
        )
    )
    return ModelList(items=models, count=len(models))


@router.get("/{model_id}", response_model=ModelRead)
def get_model(model_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Model:
    return _owned_model(db, user.id, model_id)


@router.delete("/{model_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_model(model_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    model = _owned_model(db, user.id, model_id)
    db.delete(model)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
