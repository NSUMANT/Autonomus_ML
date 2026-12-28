"""User-scoped operational events and persisted data-drift assessments."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import joblib
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from scipy.stats import chi2_contingency, ks_2samp
from sqlalchemy import select, update
from sqlalchemy.orm import selectinload

from app.api.dataset_access import dataset_path, get_owned_dataset, get_owned_version_for_dataset, read_frame
from app.api.dependencies import CurrentUser, DbSession
from app.core.config import settings
from app.core.monitoring_events import add_event
from app.models import (
    Dataset, DriftReport, Experiment, Model, ModelVersion, OperationalEvent,
    PreprocessedDataset, TrainingJob,
)
from app.schemas import TrainingJobList

router = APIRouter(prefix="/monitoring", tags=["monitoring"])


class DriftAssessmentRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: uuid.UUID
    version_id: uuid.UUID | None = None
    model_version_id: uuid.UUID | None = None
    p_value_threshold: float = Field(default=0.05, gt=0, lt=1)


def _event_read(event: OperationalEvent) -> dict[str, Any]:
    return {
        "id": str(event.id), "event_type": event.event_type, "title": event.title,
        "description": event.description, "status": event.status, "severity": event.severity,
        "entity_type": event.entity_type, "entity_id": event.entity_id,
        "is_notification": event.is_notification, "is_read": event.is_read,
        "created_at": event.created_at,
    }


@router.get("/events")
def list_activity_events(user: CurrentUser, db: DbSession, limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
    rows = list(db.scalars(select(OperationalEvent).where(
        OperationalEvent.user_id == user.id, OperationalEvent.activity_visible.is_(True))
                           .order_by(OperationalEvent.created_at.desc()).limit(limit)))
    return {"items": [_event_read(item) for item in rows], "count": len(rows)}


@router.delete("/events/activity")
def clear_activity_history(user: CurrentUser, db: DbSession) -> dict[str, int]:
    result = db.execute(update(OperationalEvent).where(
        OperationalEvent.user_id == user.id, OperationalEvent.activity_visible.is_(True)
    ).values(activity_visible=False))
    db.commit()
    return {"cleared_count": int(result.rowcount or 0)}


@router.get("/jobs", response_model=TrainingJobList)
def list_monitoring_jobs(user: CurrentUser, db: DbSession) -> TrainingJobList:
    rows = list(db.scalars(select(TrainingJob).where(
        TrainingJob.user_id == user.id, TrainingJob.monitoring_visible.is_(True)
    ).options(selectinload(TrainingJob.experiments)).order_by(TrainingJob.created_at.desc())))
    return TrainingJobList(items=rows, count=len(rows))


@router.get("/jobs/android-history", response_model=TrainingJobList)
def list_android_training_history(user: CurrentUser, db: DbSession) -> TrainingJobList:
    rows = list(db.scalars(select(TrainingJob).where(
        TrainingJob.user_id == user.id, TrainingJob.android_history_visible.is_(True)
    ).options(selectinload(TrainingJob.experiments)).order_by(TrainingJob.created_at.desc())))
    return TrainingJobList(items=rows, count=len(rows))


@router.delete("/jobs/history")
def clear_terminal_job_history(user: CurrentUser, db: DbSession) -> dict[str, int]:
    terminal = ("completed", "partially_completed", "failed", "cancelled")
    active_count = db.query(TrainingJob).filter(
        TrainingJob.user_id == user.id, TrainingJob.monitoring_visible.is_(True),
        TrainingJob.status.in_(("pending", "running")),
    ).count()
    result = db.execute(update(TrainingJob).where(
        TrainingJob.user_id == user.id, TrainingJob.monitoring_visible.is_(True),
        TrainingJob.status.in_(terminal),
    ).values(monitoring_visible=False))
    db.commit()
    return {"cleared_count": int(result.rowcount or 0), "active_count": active_count}


@router.delete("/jobs/android-history")
def clear_android_training_history(user: CurrentUser, db: DbSession) -> dict[str, Any]:
    terminal = ("completed", "partially_completed", "failed", "cancelled")
    active = ("pending", "running", "cancelling")

    # Capture one terminal-ID snapshot before the update. Jobs that are active in
    # this snapshot are never dismissed, even if a worker completes concurrently.
    terminal_ids = list(db.scalars(select(TrainingJob.id).where(
        TrainingJob.user_id == user.id,
        TrainingJob.android_history_visible.is_(True),
        TrainingJob.status.in_(terminal),
    )))
    active_count = db.query(TrainingJob).filter(
        TrainingJob.user_id == user.id,
        TrainingJob.android_history_visible.is_(True),
        TrainingJob.status.in_(active),
    ).count()
    cleared_ids: list[uuid.UUID] = []
    if terminal_ids:
        result = db.execute(update(TrainingJob).where(
            TrainingJob.user_id == user.id,
            TrainingJob.android_history_visible.is_(True),
            TrainingJob.id.in_(terminal_ids),
            TrainingJob.status.in_(terminal),
        ).values(android_history_visible=False).returning(TrainingJob.id))
        cleared_ids = list(result.scalars())
    db.commit()
    return {
        "cleared_count": len(cleared_ids),
        "active_count": active_count,
        "cleared_job_ids": [str(job_id) for job_id in cleared_ids],
    }


@router.get("/notifications")
def list_notifications(
    user: CurrentUser,
    db: DbSession,
    unread_only: bool = False,
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    query = select(OperationalEvent).where(
        OperationalEvent.user_id == user.id, OperationalEvent.is_notification.is_(True),
        OperationalEvent.notification_visible.is_(True),
    )
    if unread_only:
        query = query.where(OperationalEvent.is_read.is_(False))
    rows = list(db.scalars(query.order_by(OperationalEvent.created_at.desc()).limit(limit)))
    return {"items": [_event_read(item) for item in rows], "count": len(rows),
            "unread_count": db.query(OperationalEvent).filter(
                OperationalEvent.user_id == user.id,
                OperationalEvent.is_notification.is_(True),
                OperationalEvent.notification_visible.is_(True),
                OperationalEvent.is_read.is_(False),
            ).count()}


@router.delete("/notifications")
def clear_notifications(user: CurrentUser, db: DbSession) -> dict[str, int]:
    result = db.execute(update(OperationalEvent).where(
        OperationalEvent.user_id == user.id,
        OperationalEvent.is_notification.is_(True),
        OperationalEvent.notification_visible.is_(True),
    ).values(notification_visible=False))
    db.commit()
    return {"cleared_count": int(result.rowcount or 0)}


@router.delete("/notifications/{event_id}")
def clear_notification(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict[str, bool]:
    event = db.scalar(select(OperationalEvent).where(
        OperationalEvent.id == event_id,
        OperationalEvent.user_id == user.id,
        OperationalEvent.is_notification.is_(True),
        OperationalEvent.notification_visible.is_(True),
    ))
    if event is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    event.notification_visible = False
    db.commit()
    return {"cleared": True}


@router.patch("/notifications/{event_id}/read")
def mark_notification_read(event_id: uuid.UUID, user: CurrentUser, db: DbSession) -> dict[str, Any]:
    event = db.scalar(select(OperationalEvent).where(
        OperationalEvent.id == event_id,
        OperationalEvent.user_id == user.id,
        OperationalEvent.is_notification.is_(True),
        OperationalEvent.notification_visible.is_(True),
    ))
    if event is None:
        raise HTTPException(status_code=404, detail="Notification not found")
    event.is_read = True
    db.commit()
    db.refresh(event)
    return _event_read(event)


@router.post("/notifications/read-all")
def mark_all_notifications_read(user: CurrentUser, db: DbSession) -> dict[str, int]:
    count = db.query(OperationalEvent).filter(
        OperationalEvent.user_id == user.id,
        OperationalEvent.is_notification.is_(True),
        OperationalEvent.notification_visible.is_(True),
        OperationalEvent.is_read.is_(False),
    ).update({OperationalEvent.is_read: True}, synchronize_session=False)
    db.commit()
    return {"updated_count": count}


def _model_for_user(db, user_id: uuid.UUID, model_id: uuid.UUID) -> Model:
    model = db.scalar(select(Model).where(Model.id == model_id, Model.user_id == user_id))
    if model is None:
        raise HTTPException(status_code=404, detail="Model not found")
    return model


def _load_reference(db, user_id: uuid.UUID, model: Model, latest: ModelVersion) -> tuple[Dataset, pd.DataFrame]:
    experiment = db.get(Experiment, latest.experiment_id)
    job = db.get(TrainingJob, experiment.job_id) if experiment else None
    if job is None or job.user_id != user_id or job.dataset_id != model.source_dataset_id:
        raise HTTPException(status_code=409, detail="The saved model's training source is unavailable")
    dataset = db.scalar(select(Dataset).where(Dataset.id == job.dataset_id, Dataset.user_id == user_id))
    if dataset is None:
        raise HTTPException(status_code=404, detail="Reference dataset not found")
    if job.source_version_id:
        version = db.scalar(select(PreprocessedDataset).where(
            PreprocessedDataset.id == job.source_version_id,
            PreprocessedDataset.user_id == user_id,
            PreprocessedDataset.source_dataset_id == dataset.id,
        ))
        if version is None:
            raise HTTPException(status_code=409, detail="The model's processed reference version is unavailable")
        path = (settings.upload_dir / version.storage_key).resolve()
        root = settings.upload_dir.resolve()
    else:
        path = dataset_path(dataset).resolve()
        root = settings.upload_dir.resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(status_code=404, detail="Reference dataset file is unavailable")
    return dataset, read_frame(path)


def _distribution_test(reference: pd.Series, current: pd.Series, numeric: bool, alpha: float) -> dict[str, Any]:
    if numeric:
        ref = pd.to_numeric(reference, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna().to_numpy(dtype=float)
        cur = pd.to_numeric(current, errors="coerce").replace([np.inf, -np.inf], np.nan).dropna().to_numpy(dtype=float)
        if len(ref) < 2 or len(cur) < 2:
            return {"method": "kolmogorov_smirnov", "statistic": None, "p_value": None,
                    "reference_count": len(ref), "current_count": len(cur), "drifted": None,
                    "message": "At least two finite values in each sample are required."}
        result = ks_2samp(ref, cur)
        return {"method": "kolmogorov_smirnov", "statistic": float(result.statistic),
                "p_value": float(result.pvalue), "reference_count": len(ref),
                "current_count": len(cur), "drifted": bool(result.pvalue < alpha)}

    sentinel = "<missing>"
    ref = reference.astype("string").fillna(sentinel).astype(str)
    cur = current.astype("string").fillna(sentinel).astype(str)
    categories = sorted(set(ref.unique()) | set(cur.unique()))
    ref_counts = ref.value_counts().reindex(categories, fill_value=0).to_numpy(dtype=np.int64)
    cur_counts = cur.value_counts().reindex(categories, fill_value=0).to_numpy(dtype=np.int64)
    if len(categories) < 2:
        return {"method": "chi_square", "statistic": 0.0, "p_value": 1.0,
                "reference_count": int(ref.size), "current_count": int(cur.size), "drifted": False}
    result = chi2_contingency(np.vstack((ref_counts, cur_counts)), correction=False)
    return {"method": "chi_square", "statistic": float(result.statistic),
            "p_value": float(result.pvalue), "reference_count": int(ref.size),
            "current_count": int(cur.size), "drifted": bool(result.pvalue < alpha)}


def _feature_schema_issues(reference: pd.DataFrame, current: pd.DataFrame,
                           features: list[str], target_column: str | None,
                           numeric_features: set[str]) -> dict[str, Any]:
    missing_reference = [name for name in features if name not in reference.columns]
    missing_current = [name for name in features if name not in current.columns]
    allowed = set(features) | ({target_column} if target_column else set())
    additional = [str(name) for name in current.columns if str(name) not in allowed]
    incompatible: list[dict[str, str]] = []
    for feature in features:
        if feature in missing_reference or feature in missing_current:
            continue
        expected_numeric = feature in numeric_features
        for frame_name, frame in (("training reference", reference), ("selected dataset", current)):
            series = frame[feature]
            is_numeric = pd.api.types.is_numeric_dtype(series.dtype) and not pd.api.types.is_bool_dtype(series.dtype)
            if expected_numeric and not is_numeric:
                incompatible.append({"feature": feature, "source": frame_name,
                                     "expected": "numerical", "received": "categorical"})
            elif not expected_numeric and is_numeric:
                incompatible.append({"feature": feature, "source": frame_name,
                                     "expected": "categorical", "received": "numerical" if is_numeric else "boolean"})
            elif expected_numeric:
                values = pd.to_numeric(series, errors="coerce")
                invalid = series.notna() & values.isna()
                finite = np.isfinite(values.dropna().to_numpy(dtype=float)).all()
                if invalid.any() or not finite:
                    incompatible.append({"feature": feature, "source": frame_name,
                                         "expected": "finite numerical values", "received": "invalid numerical values"})
    return {"compatible": not (missing_reference or missing_current or additional or incompatible),
            "missing_reference_features": missing_reference,
            "missing_features": missing_current,
            "additional_features": additional,
            "incompatible_features": incompatible}


def _store_failed_drift_report(db, *, user_id, model, reference_dataset, current_dataset,
                               current_version_id, result) -> dict[str, Any]:
    report = DriftReport(user_id=user_id, model_id=model.id,
                         reference_dataset_id=reference_dataset.id,
                         current_dataset_id=current_dataset.id,
                         current_version_id=current_version_id,
                         status="assessment_failed", severity="error", result=result)
    db.add(report)
    db.flush()
    add_event(db, user_id=user_id, event_type="drift_assessment_failed",
              title="Drift assessment failed", description=result["compatibility"]["message"],
              status="assessment_failed", severity="error", entity_type="drift_report",
              entity_id=report.id)
    db.commit()
    db.refresh(report)
    return {"id": str(report.id), "model_id": str(model.id),
            "reference_dataset_id": str(reference_dataset.id),
            "current_dataset_id": str(current_dataset.id),
            "current_version_id": str(current_version_id) if current_version_id else None,
            "status": report.status, "severity": report.severity,
            "result": report.result, "created_at": report.created_at}


@router.get("/drift-reports")
def list_drift_reports(
    user: CurrentUser,
    db: DbSession,
    model_id: uuid.UUID | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, Any]:
    query = select(DriftReport).where(DriftReport.user_id == user.id)
    if model_id is not None:
        query = query.where(DriftReport.model_id == model_id)
    rows = list(db.scalars(query.order_by(DriftReport.created_at.desc()).limit(limit)))
    items = [{"id": str(item.id), "model_id": str(item.model_id),
              "reference_dataset_id": str(item.reference_dataset_id),
              "current_dataset_id": str(item.current_dataset_id),
              "current_version_id": str(item.current_version_id) if item.current_version_id else None,
              "status": item.status, "severity": item.severity, "result": item.result,
              "created_at": item.created_at} for item in rows]
    return {"items": items, "count": len(items)}


@router.post("/models/{model_id}/drift", status_code=201)
def assess_model_drift(
    model_id: uuid.UUID,
    payload: DriftAssessmentRequest,
    user: CurrentUser,
    db: DbSession,
) -> dict[str, Any]:
    model = _model_for_user(db, user.id, model_id)
    latest_query = select(ModelVersion).where(ModelVersion.model_id == model.id)
    if payload.model_version_id is not None:
        latest_query = latest_query.where(ModelVersion.id == payload.model_version_id)
    else:
        latest_query = latest_query.order_by(ModelVersion.version_number.desc()).limit(1)
    # Keep a version shared-locked while its artifact is used for this
    # assessment; version deletion waits until this request completes.
    latest_query = latest_query.with_for_update(read=True)
    latest = db.scalar(latest_query)
    if latest is None:
        if payload.model_version_id is not None:
            raise HTTPException(status_code=404, detail="Model version not found")
        raise HTTPException(status_code=409, detail="Model has no saved version")
    reference_dataset, reference = _load_reference(db, user.id, model, latest)
    current_dataset = get_owned_dataset(db, user.id, payload.dataset_id)
    if payload.version_id:
        version = get_owned_version_for_dataset(db, user.id, current_dataset.id, payload.version_id)
        current = read_frame(settings.upload_dir / version.storage_key)
        current_version_id = version.id
    else:
        current = read_frame(dataset_path(current_dataset))
        current_version_id = None

    params = latest.training_parameters or {}
    features = params.get("feature_columns") or [
        column for column in reference.columns if column != params.get("target_column")
    ]
    numeric = set(params.get("numeric_features") or [])
    if not numeric:
        numeric = {feature for feature in features if feature in reference.columns and
                   pd.api.types.is_numeric_dtype(reference[feature].dtype) and
                   not pd.api.types.is_bool_dtype(reference[feature].dtype)}
    source_experiment = db.get(Experiment, latest.experiment_id)
    source_job = db.get(TrainingJob, source_experiment.job_id) if source_experiment else None
    target_column = params.get("target_column") or (source_job.target_column if source_job else None)
    compatibility = _feature_schema_issues(
        reference, current, features, target_column, numeric
    )
    if not compatibility["compatible"]:
        parts = []
        if compatibility["missing_features"]:
            parts.append("missing required training features: " + ", ".join(compatibility["missing_features"]))
        if compatibility["additional_features"]:
            parts.append("additional features not used in training: " + ", ".join(compatibility["additional_features"]))
        if compatibility["incompatible_features"]:
            first = compatibility["incompatible_features"][0]
            parts.append(f"feature '{first['feature']}' has incompatible {first['source']} type "
                         f"(expected {first['expected']}, received {first['received']})")
        if compatibility["missing_reference_features"]:
            parts.append("saved training reference is missing features: " + ", ".join(compatibility["missing_reference_features"]))
        compatibility["message"] = "Dataset compatibility error: " + "; ".join(parts) + ". Drift tests were not run."
        failure = {"method": "schema_validation", "threshold": payload.p_value_threshold,
                   "model_version_id": str(latest.id), "model_version_number": latest.version_number,
                   "reference_rows": len(reference), "current_rows": len(current),
                   "feature_count": len(features), "evaluated_feature_count": 0,
                   "drifted_feature_count": 0, "features": [],
                   "compatibility": compatibility,
                   "model_prediction_drift": {"available": False, "drifted": None,
                                               "message": "Not evaluated because dataset schema is incompatible."},
                   "limitations": "Statistical drift tests are not run when schema compatibility fails."}
        return _store_failed_drift_report(db, user_id=user.id, model=model,
                                          reference_dataset=reference_dataset,
                                          current_dataset=current_dataset,
                                          current_version_id=current_version_id, result=failure)
    feature_results = []
    for feature in features:
        measured = _distribution_test(reference[feature], current[feature], feature in numeric,
                                     payload.p_value_threshold)
        feature_results.append({"feature": feature, **measured})
    evaluated = [row for row in feature_results if row["drifted"] is not None]
    drifted = [row for row in evaluated if row["drifted"]]
    model_prediction_drift: dict[str, Any]
    artifact = Path(latest.model_artifact_path).resolve()
    artifact_root = (Path(settings.upload_dir) / "models" / str(user.id)).resolve()
    try:
        if artifact_root not in artifact.parents or not artifact.is_file():
            raise FileNotFoundError("Saved model artifact is unavailable")
        estimator = joblib.load(artifact)
        reference_predictions = estimator.predict(reference[features])
        current_predictions = estimator.predict(current[features])
        regression = getattr(model.problem_type, "value", model.problem_type) == "regression"
        measured = _distribution_test(pd.Series(reference_predictions), pd.Series(current_predictions),
                                      regression, payload.p_value_threshold)
        model_prediction_drift = {"available": True, **measured}
    except Exception as error:
        model_prediction_drift = {"available": False, "drifted": None,
                                  "message": f"Model-output drift could not be evaluated: {str(error)[:300]}"}
    drifted_output = model_prediction_drift.get("drifted") is True
    evaluated_count = len(evaluated) + int(model_prediction_drift.get("available", False))
    drifted_count = len(drifted) + int(drifted_output)
    share = drifted_count / evaluated_count if evaluated_count else 0.0
    status_value = "assessment_failed" if evaluated_count == 0 else "drift_detected" if drifted_count else "no_drift"
    severity = "error" if status_value == "assessment_failed" else "high" if share >= 0.5 else "medium" if drifted else "none"
    result = {"method": "per_feature_statistical_tests", "threshold": payload.p_value_threshold,
              "model_version_id": str(latest.id), "model_version_number": latest.version_number,
              "reference_rows": len(reference), "current_rows": len(current),
              "feature_count": len(features), "evaluated_feature_count": evaluated_count,
              "drifted_feature_count": drifted_count, "features": feature_results,
              "compatibility": {**compatibility, "message": "Dataset schema is compatible with the model's training features."},
              "model_prediction_drift": model_prediction_drift,
              "limitations": "Numeric features use two-sample KS tests; categorical features use chi-square tests. "
                             "Model-output drift uses the saved model's predictions. P-values are not multiple-test corrected."}
    report = DriftReport(user_id=user.id, model_id=model.id,
                         reference_dataset_id=reference_dataset.id,
                         current_dataset_id=current_dataset.id,
                         current_version_id=current_version_id,
                         status=status_value, severity=severity, result=result)
    db.add(report)
    db.flush()
    if drifted_count:
        add_event(db, user_id=user.id, event_type="drift_detected", title="Data drift detected",
                  description=f"{drifted_count} of {evaluated_count} evaluated feature/output distributions drifted for model {model.name}.",
                  status=status_value, severity=severity, entity_type="drift_report", entity_id=report.id,
                  is_notification=True)
    elif status_value == "assessment_failed":
        add_event(db, user_id=user.id, event_type="drift_assessment_failed",
                  title="Drift assessment failed",
                  description="No feature or model-output statistical tests could be evaluated.",
                  status=status_value, severity="error", entity_type="drift_report", entity_id=report.id)
    db.commit()
    db.refresh(report)
    return {"id": str(report.id), "model_id": str(model.id),
            "reference_dataset_id": str(reference_dataset.id),
            "current_dataset_id": str(current_dataset.id),
            "current_version_id": str(current_version_id) if current_version_id else None,
            "status": report.status, "severity": report.severity,
            "result": report.result, "created_at": report.created_at}
