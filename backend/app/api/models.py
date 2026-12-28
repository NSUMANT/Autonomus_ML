"""Saved model collection endpoints.

Only completed training candidates may be saved, and saving is always an
explicit user action. Existing model versions are never overwritten.
"""

from __future__ import annotations

import uuid
import logging
from datetime import datetime, timezone
from typing import Any
from pathlib import Path
import joblib

from fastapi import APIRouter, HTTPException, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import selectinload
import pandas as pd

from app.api.dependencies import CurrentUser, DbSession
from app.core.config import settings
from app.core.monitoring_events import add_event
from app.models import (
    Dataset,
    DriftReport,
    Experiment,
    JobStatus,
    Model,
    ModelVersion,
    PreprocessedDataset,
    TrainingJob,
)
from app.schemas import ModelList, ModelRead, SaveModelRequest
from app.api.dataset_access import dataset_path, read_frame

router = APIRouter(prefix="/models", tags=["models"])
logger = logging.getLogger(__name__)


class PredictionRequest(BaseModel):
    rows: list[dict[str, object]] = Field(min_length=1, max_length=10000)
    version_id: uuid.UUID | None = None


class PredictionProbability(BaseModel):
    class_label: Any
    probability: float


class PredictionResponse(BaseModel):
    model_id: str
    model_name: str
    algorithm: str
    problem_type: str
    version: int
    version_id: str
    predictions: list[Any]
    predicted_label: Any | None = None
    predicted_encoded_value: Any | None = None
    predicted_labels: list[Any] | None = None
    probabilities: list[dict[str, float]] | None = None
    probability_pairs: list[list[PredictionProbability]] | None = None
    warnings: list[dict[str, Any]]
    prediction_metadata: dict[str, Any]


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


def _model_read_with_version_lineage(db, model: Model) -> ModelRead:
    """Return saved versions with dataset/job provenance recovered from their experiment.

    Older versions predate dataset metadata inside training_parameters. The
    version -> experiment -> training job relationship is authoritative for
    the dataset actually used, and is still ownership checked here.
    """
    response = ModelRead.model_validate(model)
    versions_by_id = {str(version.id): version for version in model.versions}
    for version_response in response.versions:
        stored_version = versions_by_id.get(str(version_response.id))
        if stored_version is None:
            continue
        experiment = db.get(Experiment, stored_version.experiment_id)
        job = db.get(TrainingJob, experiment.job_id) if experiment else None
        if job is None or job.user_id != model.user_id:
            continue
        dataset = db.scalar(select(Dataset).where(
            Dataset.id == job.dataset_id, Dataset.user_id == model.user_id
        ))
        if dataset is None:
            continue
        params = dict(version_response.training_parameters or {})
        params.update({
            "dataset_id": str(dataset.id),
            "dataset_name": dataset.name,
            "source_model_id": str(job.source_model_id) if job.source_model_id else None,
        })
        params.setdefault("preprocessing_enabled", job.preprocessing_enabled)
        params.setdefault("preprocessing_config", dict(job.preprocessing_config or {}))
        if job.target_column:
            params.setdefault("target_column", job.target_column)
        if not params.get("feature_columns"):
            artifact = Path(stored_version.model_artifact_path).resolve()
            artifact_root = (Path(settings.upload_dir) / "models" / str(model.user_id)).resolve()
            try:
                if artifact_root in artifact.parents and artifact.is_file():
                    pipeline = joblib.load(artifact)
                    params["feature_columns"] = [str(column) for column in getattr(pipeline, "feature_names_in_", [])]
            except Exception:
                pass
            if not params.get("feature_columns"):
                source_version = db.get(PreprocessedDataset, job.source_version_id) if job.source_version_id else None
                columns = source_version.columns if source_version and source_version.user_id == model.user_id else dataset.columns
                params["feature_columns"] = [
                    str(column.get("name")) for column in columns or []
                    if column.get("name") and column.get("name") != params.get("target_column")
                ]
        if experiment.parameters and experiment.parameters.get("source_model_version_id"):
            params["source_model_version_id"] = experiment.parameters["source_model_version_id"]
        elif job.job_type == "retraining" and job.source_model_id == model.id:
            # Legacy retraining jobs stored their source model ID but not the
            # exact version. Recover the newest version that already existed
            # when the job was created; never infer from later versions.
            prior_versions = [
                item for item in model.versions
                if item.id != stored_version.id
                and item.version_number < stored_version.version_number
                and item.created_at <= job.created_at
            ]
            if prior_versions:
                source_version = max(prior_versions, key=lambda item: item.version_number)
                params["source_model_version_id"] = str(source_version.id)
                params["source_model_version_recovered"] = True
        version_response.training_parameters = params
    return response


def _native_value(value):
    return value.item() if hasattr(value, "item") else value


def _class_mapping(pipeline, training_parameters: dict) -> list | None:
    labels = training_parameters.get("class_labels")
    if not isinstance(labels, list):
        labels = getattr(pipeline, "_target_classes", None)
    return labels if isinstance(labels, (list, tuple)) and labels else None


def _decode_class(value, labels: list | None):
    value = _native_value(value)
    if labels is None:
        return value
    try:
        index = int(value)
        if float(value) == index and 0 <= index < len(labels):
            return labels[index]
    except (TypeError, ValueError, OverflowError):
        pass
    return value


def _recover_legacy_class_mapping(db, user_id, model, version, pipeline) -> list | None:
    """Recover legacy LabelEncoder classes only from this model's exact owned source.

    Older artifacts stored integer-encoded targets but omitted the fitted label
    mapping. Recovery follows the saved model version -> experiment -> training
    job and reads only that job's exact original/processed dataset version.
    Ambiguous or inconsistent mappings are deliberately left unavailable.
    """
    experiment = db.get(Experiment, version.experiment_id)
    if experiment is None:
        return None
    job = db.get(TrainingJob, experiment.job_id)
    if (job is None or job.user_id != user_id
            or job.problem_type != "classification" or not job.target_column):
        return None
    dataset = db.scalar(select(Dataset).where(
        Dataset.id == job.dataset_id, Dataset.user_id == user_id
    ))
    if dataset is None:
        return None
    try:
        if job.source_version_id is not None:
            source = db.scalar(select(PreprocessedDataset).where(
                PreprocessedDataset.id == job.source_version_id,
                PreprocessedDataset.user_id == user_id,
                PreprocessedDataset.source_dataset_id == dataset.id,
            ))
            if source is None:
                return None
            frame = read_frame(settings.upload_dir / source.storage_key)
        else:
            frame = read_frame(dataset_path(dataset))
        if job.target_column not in frame.columns:
            return None
        target = frame[job.target_column].dropna()
        if target.empty:
            return None

        # Historical training encoded target.astype(str) with LabelEncoder.
        # Require a one-to-one string representation before reversing that step.
        pairs = [(str(value), value.item() if hasattr(value, "item") else value)
                 for value in target.unique()]
        if len({key for key, _ in pairs}) != len(pairs):
            return None
        from sklearn.preprocessing import LabelEncoder
        ordered_strings = list(LabelEncoder().fit([key for key, _ in pairs]).classes_)
        original_by_string = dict(pairs)
        labels = [original_by_string[key] for key in ordered_strings]
        estimator = getattr(pipeline, "named_steps", {}).get("model", pipeline)
        classes = getattr(estimator, "classes_", None)
        if classes is None or len(classes) != len(labels):
            return None
        encoded_classes = [_native_value(value) for value in classes]
        if encoded_classes != list(range(len(labels))):
            return None

        params = dict(version.training_parameters or {})
        params["class_labels"] = labels
        version.training_parameters = params
        # Persist the repaired metadata for subsequent processes/restarts. The
        # model artifact itself is left untouched.
        db.commit()
        return labels
    except Exception:
        db.rollback()
        return None


@router.post("", response_model=ModelRead, status_code=status.HTTP_201_CREATED)
def save_model(payload: SaveModelRequest, user: CurrentUser, db: DbSession) -> ModelRead:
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

    try:
        if db.scalar(select(ModelVersion).where(ModelVersion.experiment_id == experiment.id)) is not None:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail="This training candidate has already been saved")
        if payload.model_id is not None:
            # The model row lock serializes version-number allocation for this
            # identity; the unique constraints are the final concurrency guard.
            model = db.scalar(select(Model).where(
                Model.id == payload.model_id, Model.user_id == user.id
            ).options(selectinload(Model.versions)).with_for_update())
            if model is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
            source_version_id = (experiment.parameters or {}).get("source_model_version_id")
            if job.job_type == "retraining":
                if job.source_model_id != model.id or not source_version_id:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="This retraining candidate does not belong to the selected saved model",
                    )
                source_version = next((item for item in model.versions if str(item.id) == str(source_version_id)), None)
                if source_version is None or experiment.algorithm != source_version.algorithm:
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail="The retraining candidate algorithm or source version does not match this model",
                    )
            if model.problem_type != job.problem_type or (
                job.job_type != "retraining" and model.source_dataset_id != dataset.id
            ):
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="The candidate does not match this model's problem type or training lineage",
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
        version_number = max(int(model.next_version_number or 1), int(highest_version or 0) + 1)
        model.next_version_number = version_number + 1
        version = ModelVersion(
            model_id=model.id,
            version_number=version_number,
            experiment_id=experiment.id,
            algorithm=experiment.algorithm,
            metrics=experiment.metrics or {},
            model_artifact_path=experiment.model_artifact_path,
            preprocessing_artifact_path=experiment.preprocessing_artifact_path,
            training_parameters=experiment.parameters or {},
        )
        db.add(version)
        db.flush()
        if job.job_type == "retraining":
            add_event(
                db, user_id=user.id, event_type="retraining_version_saved",
                title=f"{model.name} v{version.version_number} is available",
                description=(f"{experiment.algorithm} was saved as version v{version.version_number} of "
                             f"{model.name}. The model version history now includes this candidate."),
                status="completed", severity="success", entity_type="model_version",
                entity_id=version.id, is_notification=True,
            )
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Candidate already saved or model version changed concurrently; refresh and retry") from error
    except HTTPException:
        db.rollback()
        raise
    except SQLAlchemyError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Candidate save failed before commit. No model version was created; refresh and retry.",
        ) from error
    db.refresh(model)
    refreshed = _owned_model(db, user.id, model.id)
    return _model_read_with_version_lineage(db, refreshed)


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
    return ModelList(items=[_model_read_with_version_lineage(db, model) for model in models], count=len(models))


@router.get("/{model_id}", response_model=ModelRead)
def get_model(model_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ModelRead:
    return _model_read_with_version_lineage(db, _owned_model(db, user.id, model_id))


@router.get("/{model_id}/versions", response_model=ModelRead)
def get_model_versions(model_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ModelRead:
    return _model_read_with_version_lineage(db, _owned_model(db, user.id, model_id))


@router.get("/{model_id}/prediction-schema")
def get_prediction_schema(model_id: uuid.UUID, user: CurrentUser, db: DbSession, version_id: uuid.UUID | None = None) -> dict:
    model = _owned_model(db, user.id, model_id)
    if not model.versions:
        raise HTTPException(status_code=409, detail="Model has no saved versions")
    version_query = select(ModelVersion).where(ModelVersion.model_id == model.id)
    if version_id is not None:
        version_query = version_query.where(ModelVersion.id == version_id)
    else:
        version_query = version_query.order_by(ModelVersion.version_number.desc()).limit(1)
    # A shared row lock lets an in-flight prediction-schema request finish
    # before a concurrent version deletion cleans up its artifacts.
    version = db.scalar(version_query.with_for_update(read=True))
    if version is None:
        raise HTTPException(status_code=404, detail="Model version not found")
    params = version.training_parameters or {}
    columns = params.get("feature_columns") or []
    if not columns:
        artifact = Path(version.model_artifact_path).resolve()
        root = (Path(settings.upload_dir) / "models" / str(user.id)).resolve()
        if root not in artifact.parents or not artifact.is_file():
            raise HTTPException(status_code=404, detail="Model artifact is unavailable")
        try:
            fitted_pipeline = joblib.load(artifact)
            columns = list(getattr(fitted_pipeline, "feature_names_in_", []))
        except Exception as error:
            raise HTTPException(status_code=422, detail=f"Model feature metadata is unavailable: {error}") from error
    numeric = set(params.get("numeric_features") or [])
    categorical = set(params.get("categorical_features") or [])
    category_values = params.get("categorical_values") or {}
    dataset_id = params.get("dataset_id")
    if not dataset_id:
        version_experiment = db.get(Experiment, version.experiment_id)
        version_job = db.get(TrainingJob, version_experiment.job_id) if version_experiment else None
        if version_job is not None and version_job.user_id == user.id:
            dataset_id = version_job.dataset_id
    if isinstance(dataset_id, str):
        try:
            dataset_id = uuid.UUID(dataset_id)
        except ValueError:
            dataset_id = None
    dataset = db.scalar(select(Dataset).where(
        Dataset.id == dataset_id, Dataset.user_id == user.id
    )) if dataset_id else model.source_dataset
    if dataset is None:
        dataset = model.source_dataset
    return {
        "model_id": str(model.id), "model_name": model.name,
        "algorithm": version.algorithm, "version": version.version_number, "version_id": str(version.id),
        "problem_type": getattr(model.problem_type, "value", model.problem_type),
        "target_column": params.get("target_column"),
        "dataset_id": str(dataset.id), "dataset_name": dataset.name,
        "features": [{
            "name": column,
            "type": "number" if column in numeric else "boolean" if column in categorical and category_values.get(column) and set(category_values[column]) <= {"True", "False", "true", "false"} else "categorical" if column in categorical else "text",
            "required": True,
            "categories": category_values.get(column, []),
            "allow_custom": column in categorical,
        } for column in columns],
    }


@router.post("/{model_id}/predict", response_model=PredictionResponse)
def predict(model_id: uuid.UUID, payload: PredictionRequest, user: CurrentUser, db: DbSession) -> dict:
    model = _owned_model(db, user.id, model_id)
    if not model.versions:
        raise HTTPException(status_code=409, detail="Model has no saved versions")
    version_query = select(ModelVersion).where(ModelVersion.model_id == model.id)
    if payload.version_id is not None:
        version_query = version_query.where(ModelVersion.id == payload.version_id)
    else:
        version_query = version_query.order_by(ModelVersion.version_number.desc()).limit(1)
    # Keep the version row protected until this request has loaded and used the
    # artifact. PostgreSQL's FOR SHARE lock is compatible with other readers
    # and serializes physical cleanup against an in-flight prediction.
    latest = db.scalar(version_query.with_for_update(read=True))
    if latest is None:
        raise HTTPException(status_code=404, detail="Model version not found")
    artifact = Path(latest.model_artifact_path).resolve()
    artifact_root = (Path(settings.upload_dir) / "models" / str(user.id)).resolve()
    if artifact_root not in artifact.parents or not artifact.is_file():
        raise HTTPException(status_code=404, detail="Model artifact is unavailable")
    try:
        pipeline = joblib.load(artifact)
        import pandas as pd
        expected = list(getattr(pipeline, "feature_names_in_", [])) or list(latest.training_parameters.get("feature_columns", []))
        if not expected:
            raise ValueError("Saved model does not contain feature metadata")
        for row_index, row in enumerate(payload.rows):
            missing = [column for column in expected if column not in row or row[column] is None or row[column] == ""]
            extra = [column for column in row if column not in expected]
            if missing:
                raise ValueError(f"Row {row_index + 1} is missing required features: {', '.join(missing)}")
            if extra:
                raise ValueError(f"Row {row_index + 1} contains unknown features: {', '.join(extra)}")
            invalid = [column for column in expected if not isinstance(row[column], (str, int, float, bool))]
            if invalid:
                raise ValueError(f"Row {row_index + 1} has non-scalar values for: {', '.join(invalid)}")
        frame = pd.DataFrame(payload.rows, columns=expected)
        for column in latest.training_parameters.get("numeric_features", []):
            frame[column] = pd.to_numeric(frame[column], errors="raise")
            import numpy as np
            if not np.isfinite(frame[column].to_numpy(dtype=float)).all():
                raise ValueError(f"Feature '{column}' must contain finite numbers")
        for column in latest.training_parameters.get("categorical_features", []):
            frame[column] = frame[column].map(lambda value: str(value) if value is not None else value)
        predictions = pipeline.predict(frame)
        params = latest.training_parameters or {}
        class_labels = _class_mapping(pipeline, params)
        if class_labels is None and getattr(model.problem_type, "value", model.problem_type) == "classification":
            class_labels = _recover_legacy_class_mapping(db, user.id, model, latest, pipeline)
            if class_labels is None:
                # The helper may have rolled back; re-fetch the still-owned model
                # metadata before constructing a response.
                db.refresh(latest)
                params = latest.training_parameters or {}
        output = [_decode_class(value, class_labels) for value in predictions]
        probabilities = None
        probability_pairs = None
        if hasattr(pipeline, "predict_proba"):
            raw = pipeline.predict_proba(frame)
            fitted_classes = getattr(pipeline, "classes_", None)
            if fitted_classes is None and hasattr(pipeline, "named_steps"):
                fitted_classes = getattr(pipeline.named_steps.get("model"), "classes_", None)
            class_ids = list(fitted_classes) if fitted_classes is not None else list(range(raw.shape[1]))
            probability_labels = [str(_decode_class(value, class_labels)) for value in class_ids]
            probabilities = [
                {label: float(score) for label, score in zip(probability_labels, row)}
                for row in raw
            ]
            probability_pairs = [
                [{"class_label": _decode_class(class_id, class_labels), "probability": float(score)}
                 for class_id, score in zip(class_ids, row)]
                for row in raw
            ]
        warnings = []
        feature_ranges = params.get("feature_ranges") or {}
        for row_index, (_, row) in enumerate(frame.iterrows()):
            for column, bounds in feature_ranges.items():
                if column not in row or not isinstance(bounds, dict):
                    continue
                value = float(row[column])
                minimum, maximum = bounds.get("min"), bounds.get("max")
                if (minimum is not None and value < minimum) or (maximum is not None and value > maximum):
                    warnings.append({
                        "row": row_index + 1,
                        "feature": column,
                        "value": value,
                        "training_min": minimum,
                        "training_max": maximum,
                        "message": f"{column} is outside the observed training range [{minimum}, {maximum}].",
                    })
    except Exception as error:
        raise HTTPException(status_code=422, detail=f"Prediction input is invalid: {error}") from error
    task = getattr(model.problem_type, "value", model.problem_type)
    first_encoded = _native_value(predictions[0]) if len(predictions) else None
    return {"model_id": str(model.id), "model_name": model.name, "algorithm": latest.algorithm,
            "problem_type": task,
            "version": latest.version_number, "version_id": str(latest.id), "predictions": output,
            "predicted_label": output[0] if task == "classification" and output else None,
            "predicted_encoded_value": first_encoded if task == "classification" else None,
            "predicted_labels": output if task == "classification" else None,
            "probabilities": probabilities, "probability_pairs": probability_pairs,
            "warnings": warnings,
            "prediction_metadata": {"class_labels_available": class_labels is not None if task == "classification" else None,
                                    "class_labels": class_labels if task == "classification" and class_labels is not None else None,
                                    "target_column": (latest.training_parameters or {}).get("target_column")}}


@router.delete("/{model_id}/versions/{version_id}", response_model=ModelRead)
def delete_model_version(
    model_id: uuid.UUID,
    version_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
) -> ModelRead:
    """Delete one saved version, retaining the parent identity and audit history."""
    # Lock the parent first. Version creation and retraining use the same lock,
    # so no new job/version can race the in-use check or artifact cleanup.
    model = db.scalar(
        select(Model)
        .where(Model.id == model_id, Model.user_id == user.id)
        .with_for_update()
    )
    if model is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    version = db.scalar(
        select(ModelVersion)
        .where(ModelVersion.id == version_id, ModelVersion.model_id == model.id)
        .with_for_update()
    )
    if version is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model version not found")

    active_job_id = db.scalar(
        select(TrainingJob.id)
        .where(
            TrainingJob.user_id == user.id,
            TrainingJob.source_model_id == model.id,
            TrainingJob.status.in_([JobStatus.pending, JobStatus.running, JobStatus.cancelling]),
        )
        .limit(1)
    )
    if active_job_id is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A saved version cannot be deleted while a retraining job for this model is active.",
        )

    experiment = db.scalar(
        select(Experiment).where(Experiment.id == version.experiment_id).with_for_update()
    )
    artifact_root = (Path(settings.upload_dir) / "models" / str(user.id)).resolve()
    candidate_paths = {
        Path(path).resolve()
        for path in (version.model_artifact_path, version.preprocessing_artifact_path)
        if path
    }
    # Never remove paths outside this user's model storage root. Even if a
    # legacy row contains an unusual path, deleting its database version must
    # not become a filesystem traversal primitive.
    managed_paths = {path for path in candidate_paths if artifact_root in path.parents}
    other_version_artifacts = db.execute(
        select(ModelVersion.model_artifact_path, ModelVersion.preprocessing_artifact_path)
        .where(ModelVersion.id != version.id)
    ).all()
    other_experiment_artifacts = db.execute(
        select(Experiment.model_artifact_path, Experiment.preprocessing_artifact_path)
        .where(Experiment.id != version.experiment_id)
    ).all()

    def referenced_elsewhere(artifact: Path) -> bool:
        references = [path for row in (*other_version_artifacts, *other_experiment_artifacts) for path in row if path]
        return any(Path(path).resolve() == artifact for path in references)

    safe_to_remove: set[Path] = set()
    for artifact in managed_paths:
        if not referenced_elsewhere(artifact):
            safe_to_remove.add(artifact)

    # Preserve the experiment/job rows as audit history. Clear only the
    # artifact pointers that are exclusively owned by the deleted version.
    if experiment is not None:
        if experiment.model_artifact_path and Path(experiment.model_artifact_path).resolve() in safe_to_remove:
            experiment.model_artifact_path = None
        if experiment.preprocessing_artifact_path and Path(experiment.preprocessing_artifact_path).resolve() in safe_to_remove:
            experiment.preprocessing_artifact_path = None
        experiment_parameters = dict(experiment.parameters or {})
        experiment_parameters.update({
            "saved_model_version_deleted": True,
            "deleted_saved_model_id": str(model.id),
            "deleted_saved_model_version_id": str(version.id),
            "deleted_saved_model_version_number": version.version_number,
            "saved_model_version_deleted_at": datetime.now(timezone.utc).isoformat(),
        })
        experiment.parameters = experiment_parameters
    add_event(
        db,
        user_id=user.id,
        event_type="model_version_deleted",
        title=f"{model.name} v{version.version_number} was deleted",
        description=(f"Saved model version v{version.version_number} of {model.name} was deleted. "
                     "Its training job and experiment record remain available for audit."),
        status="deleted",
        entity_type="model_version",
        entity_id=version.id,
        severity="warning",
    )
    db.delete(version)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The saved version is still referenced by another record and cannot be deleted.",
        ) from error
    except SQLAlchemyError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The saved version could not be deleted. No database changes were committed.",
        ) from error

    # Filesystem cleanup follows the successful transaction. A failed unlink
    # leaves an unreferenced orphan, never a database row pointing at a missing
    # artifact. Historical training records remain available without artifacts.
    for artifact in safe_to_remove:
        try:
            artifact.unlink(missing_ok=True)
        except OSError:
            logger.warning("Could not remove unreferenced model artifact %s", artifact)

    db.expire_all()
    refreshed_model = _owned_model(db, user.id, model.id)
    return _model_read_with_version_lineage(db, refreshed_model)


@router.delete("/{model_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_model(model_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    model = _owned_model(db, user.id, model_id)
    active_job = db.scalar(
        select(TrainingJob.id).where(
            TrainingJob.user_id == user.id,
            TrainingJob.source_model_id == model.id,
            TrainingJob.status.in_([JobStatus.pending, JobStatus.running, JobStatus.cancelling]),
        ).limit(1)
    )
    if active_job is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Model cannot be deleted while a retraining job is active")
    try:
        # DriftReport has no ORM relationship to Model. Delete these explicitly
        # so behavior is consistent even on databases with FK cascades disabled.
        db.execute(delete(DriftReport).where(DriftReport.model_id == model.id, DriftReport.user_id == user.id))
        db.delete(model)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                            detail="Model cannot be deleted while related records reference it") from None
    except SQLAlchemyError as error:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail="Could not delete the saved model") from error
    return Response(status_code=status.HTTP_204_NO_CONTENT)
