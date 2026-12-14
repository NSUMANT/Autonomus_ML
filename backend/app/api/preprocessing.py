"""Authenticated preprocessing endpoints.

Provides dataset profiling, missing/duplicate/outlier analysis, preprocessing
preview/apply, configuration save/retrieve, and export. All endpoints scope
by authenticated user ownership via the existing `CurrentUser` dependency.
"""

from typing import Any

import json
import os
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException, Response, status
from fastapi.responses import FileResponse
import pandas as pd

from sqlalchemy import delete, select
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import CurrentUser, DbSession
from app.api.dataset_access import (
    get_owned_dataset,
    get_owned_preprocessed_dataset,
    get_owned_version_for_dataset,
    load_dataset_frame,
    read_frame,
    version_number_for_name,
)
from app.core.config import settings
from app.models import Dataset, PreprocessedDataset, PreprocessingSession, PreprocessingOperation, PreprocessingJob
from ml_engine.preprocessing.engine import (
    PreprocessingPipeline,
    PreprocessingService,
)
from ml_engine.preprocessing.profiling import IDENTIFIER_NAME_PATTERN
from app.schemas import (
    MissingValueStrategy,
    MissingValueAnalysis,
    DuplicateAnalysis,
    OutlierAnalysisRequest,
    OutlierAnalysisResult,
    EncodingRequest,
    EncodingResult,
    ScalingRequest,
    ScalingResult,
    TypeConversionRequest,
    TypeConversionResult,
    FeatureCleaningRequest,
    FeatureCleaningResult,
    PipelineStep,
    PipelineConfig,
    ProfileResponse,
    SavePreprocessedVersionRequest,
    PreprocessedDatasetRead,
    PreprocessedDatasetList,
    PreviewPreprocessingRequest,
    PreviewPreprocessingResponse,
    PreviewStepResult,
    RestoreVersionRequest,
    RollbackVersionRequest,
    PreprocessingSessionState,
    PreprocessingSessionRead,
    ApplyOperationRequest,
    ApplyOperationResponse,
    ApplyBatchRequest,
    ApplyBatchResponse,
    BatchStepResult,
    UndoRedoResponse,
    SessionPreviewResponse,
    PreprocessingOperationRead,
    PreprocessingJobCreate,
    PreprocessingJobRead,
    PreprocessingJobList,
)

router = APIRouter(prefix="/preprocessing", tags=["preprocessing"])

service = PreprocessingService()

# Operations accepted by the session/preview pipeline. Kept in one place so the
# validator and the executor cannot drift apart.
ALLOWED_OPERATIONS = {
    "convert_type",
    "impute_missing",
    "remove_duplicates",
    "detect_outliers",
    "handle_outliers",
    "label_encode",
    "onehot_encode",
    "ordinal_encode",
    "scale",
    "type_convert",
    "drop_column",
    "trim_whitespace",
    "normalize_categorical",
    "remove_constant_cols",
    "remove_duplicate_cols",
    "rename_column",
}
OPERATIONS_REQUIRING_COLUMN = {
    "convert_type",
    "impute_missing",
    "handle_outliers",
    "detect_outliers",
    "label_encode",
    "onehot_encode",
    "ordinal_encode",
    "scale",
    "type_convert",
    "drop_column",
    "trim_whitespace",
    "normalize_categorical",
    "rename_column",
}


# --- Profiling ---

def _profile_response(dataset_id: uuid.UUID, dataset_name: str, frame: pd.DataFrame) -> ProfileResponse:
    profile = service.profile_dataset(frame)
    return ProfileResponse(
        dataset_id=dataset_id,
        dataset_name=dataset_name,
        row_count=profile["row_count"],
        column_count=profile["column_count"],
        missing_cells=profile["missing_cells"],
        missing_percentage=profile["missing_percentage"],
        complete_rows=profile["complete_rows"],
        complete_percentage=profile["complete_percentage"],
        duplicate_rows=profile["duplicate_rows"],
        duplicate_percentage=profile["duplicate_percentage"],
        numeric_column_count=profile["numeric_column_count"],
        categorical_column_count=profile["categorical_column_count"],
        constant_columns=profile["constant_columns"],
        identifier_columns=profile["identifier_columns"],
        target_suggestions=profile["target_suggestions"],
        quality_issues=profile["quality_issues"],
        columns=profile["columns"],
        preview=profile["preview"],
    )


def _load_profile_frame(db: DbSession, user_id: uuid.UUID, dataset_id: uuid.UUID, version_id: uuid.UUID | None):
    dataset = get_owned_dataset(db, user_id, dataset_id)
    if version_id is None:
        _, frame = load_dataset_frame(db, user_id, dataset_id)
        return dataset, dataset.name, frame
    version = get_owned_version_for_dataset(db, user_id, dataset_id, version_id)
    return dataset, version.name, read_frame(settings.upload_dir / version.storage_key)


@router.get("/profile/{dataset_id}", response_model=ProfileResponse)
def preprocessing_profile(
    dataset_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    version_id: uuid.UUID | None = None,
) -> ProfileResponse:
    """Generate a complete quality profile for an original dataset or a saved version."""

    dataset, dataset_name, frame = _load_profile_frame(db, user.id, dataset_id, version_id)
    return _profile_response(dataset.id, dataset_name, frame)


@router.get("/missing/{dataset_id}", response_model=MissingValueAnalysis)
def preprocessing_missing_analysis(
    dataset_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    version_id: uuid.UUID | None = None,
) -> MissingValueAnalysis:
    """Per-column missing value analysis with strategy recommendations."""

    _, _, frame = _load_profile_frame(db, user.id, dataset_id, version_id)
    return service.profile_missing_values(frame)


@router.get("/duplicates/{dataset_id}", response_model=DuplicateAnalysis)
def preprocessing_duplicate_analysis(
    dataset_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    version_id: uuid.UUID | None = None,
) -> DuplicateAnalysis:
    """Detect and preview duplicate rows in a dataset or selected version."""

    _, _, frame = _load_profile_frame(db, user.id, dataset_id, version_id)
    return service.profile_duplicates(frame)


@router.post("/outliers/{dataset_id}", response_model=OutlierAnalysisResult)
def preprocessing_outlier_analysis(
    dataset_id: uuid.UUID,
    payload: OutlierAnalysisRequest,
    user: CurrentUser,
    db: DbSession,
) -> OutlierAnalysisResult:
    """Detect and optionally handle outliers in numerical columns."""

    dataset = db.scalar(
        select(Dataset).where(Dataset.id == dataset_id, Dataset.user_id == user.id)
    )
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")

    from app.api.dataset_access import load_dataset_frame
    _, frame = load_dataset_frame(db, user.id, dataset.id)

    new_frame, reports = service.handle_outliers(
        frame,
        columns=payload.columns,
        method=payload.method,
        threshold=payload.threshold,
        handling=payload.handling,
    )

    return OutlierAnalysisResult(
        dataset_id=dataset.id,
        row_count_before=len(frame),
        row_count_after=len(new_frame),
        rows_removed=sum(r.get("rows_removed", 0) for r in reports if "rows_removed" in r),
        handling=payload.handling,
        columns=payload.columns,
        results=reports,
    )


# --- Missing Value Handling ---

@router.post("/missing/apply", response_model=dict[str, Any])
def preprocessing_apply_missing(
    payload: MissingValueStrategy,
    user: CurrentUser,
    db: DbSession,
) -> dict[str, Any]:
    """Apply missing value handling strategies per column."""

    dataset = db.scalar(
        select(Dataset).where(Dataset.id == payload.dataset_id, Dataset.user_id == user.id)
    )
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")

    from app.api.dataset_access import load_dataset_frame
    _, frame = load_dataset_frame(db, user.id, dataset.id)

    new_frame, reports = service.handle_missing_values(frame, payload.strategies)
    return {
        "dataset_id": dataset.id,
        "rows_removed": sum(r.get("rows_dropped", 0) for r in reports),
        "columns_processed": len(reports),
        "reports": reports,
    }


# --- Duplicate Removal ---

@router.post("/duplicates/remove", response_model=dict[str, Any])
def preprocessing_remove_duplicates(
    user: CurrentUser,
    db: DbSession,
    dataset_id: uuid.UUID,
    keep: str = "first",
) -> dict[str, Any]:
    """Remove duplicate rows from a dataset."""

    dataset = db.scalar(
        select(Dataset).where(Dataset.id == dataset_id, Dataset.user_id == user.id)
    )
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")

    from app.api.dataset_access import load_dataset_frame
    _, frame = load_dataset_frame(db, user.id, dataset.id)

    new_frame, report = service.remove_duplicate_rows(frame, keep=keep)
    return {
        "dataset_id": dataset.id,
        "rows_removed": report["rows_removed"],
        "row_count_before": report["row_count_before"],
        "row_count_after": report["row_count_after"],
        "unique_rows": report["row_count_after"],
    }


# --- Categorical Encoding ---

@router.post("/encode", response_model=EncodingResult)
def preprocessing_encode_categorical(
    payload: EncodingRequest,
    user: CurrentUser,
    db: DbSession,
) -> EncodingResult:
    """Encode categorical columns using the specified encoding type."""

    dataset = db.scalar(
        select(Dataset).where(Dataset.id == payload.dataset_id, Dataset.user_id == user.id)
    )
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")

    from app.api.dataset_access import load_dataset_frame
    _, frame = load_dataset_frame(db, user.id, dataset.id)
    missing = [column for column in payload.columns if column not in frame.columns]
    if missing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Column(s) not found: {', '.join(missing)}")
    operation = {"onehot": "onehot_encode", "label": "label_encode", "ordinal": "ordinal_encode"}[payload.encoding_type]
    _validate_column_types(
        frame,
        operation,
        payload.columns,
        {"allow_high_cardinality": payload.allow_high_cardinality},
    )

    new_frame, reports = service.encode_categorical(
        frame,
        columns=payload.columns,
        encoding_type=payload.encoding_type,
        orders=payload.orders,
        drop_first=payload.drop_first,
    )

    return EncodingResult(
        dataset_id=dataset.id,
        encoding_type=payload.encoding_type,
        columns_encoded=len(payload.columns),
        new_columns=[
            name
            for report in reports
            for name in report.get("new_columns", [])
        ],
        reports=reports,
    )


# --- Feature Scaling ---

@router.post("/scale", response_model=ScalingResult)
def preprocessing_scale_features(
    payload: ScalingRequest,
    user: CurrentUser,
    db: DbSession,
) -> ScalingResult:
    """Scale numerical features using the specified scaler type."""

    dataset = db.scalar(
        select(Dataset).where(Dataset.id == payload.dataset_id, Dataset.user_id == user.id)
    )
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")

    from app.api.dataset_access import load_dataset_frame
    _, frame = load_dataset_frame(db, user.id, dataset.id)
    missing = [column for column in payload.columns if column not in frame.columns]
    if missing:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Column(s) not found: {', '.join(missing)}")
    _validate_column_types(frame, "scale", payload.columns, {})

    new_frame, states = service.scale_features(
        frame,
        columns=payload.columns,
        scaler_type=payload.scaler_type,
        feature_range=payload.feature_range,
    )

    return ScalingResult(
        dataset_id=dataset.id,
        scaler_type=payload.scaler_type,
        columns_scaled=len(payload.columns),
        fitted_parameters=[
            {
                "column": column,
                "scaler_type": state.scaler_type,
                "mean": state.mean,
                "scale": state.scale,
                "min_val": state.min_val,
                "max_val": state.max_val,
                "data_range": state.data_range,
            }
            for column, state in zip(payload.columns, states)
        ],
        row_count_before=len(frame),
        row_count_after=len(new_frame),
    )


# --- Type Conversion ---

@router.post("/convert-type", response_model=TypeConversionResult)
def preprocessing_type_conversion(
    payload: TypeConversionRequest,
    user: CurrentUser,
    db: DbSession,
) -> TypeConversionResult:
    """Convert a column to a different data type."""

    dataset = db.scalar(
        select(Dataset).where(Dataset.id == payload.dataset_id, Dataset.user_id == user.id)
    )
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")

    from app.api.dataset_access import load_dataset_frame
    _, frame = load_dataset_frame(db, user.id, dataset.id)

    new_frame, report = service.convert_type(frame, payload.column, payload.target_type)
    return TypeConversionResult(
        dataset_id=dataset.id,
        column=payload.column,
        target_type=payload.target_type,
        original_dtype=report.get("original_dtype", str(frame[payload.column].dtype)),
        final_dtype=report.get("final_dtype", str(new_frame[payload.column].dtype)),
        errors=report.get("errors", []),
        invalid_count=report.get("invalid_count", 0),
    )


# --- Feature Cleaning ---

@router.post("/clean", response_model=FeatureCleaningResult)
def preprocessing_feature_cleaning(
    payload: FeatureCleaningRequest,
    user: CurrentUser,
    db: DbSession,
) -> FeatureCleaningResult:
    """Apply feature cleaning operations."""

    dataset = db.scalar(
        select(Dataset).where(Dataset.id == payload.dataset_id, Dataset.user_id == user.id)
    )
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")

    from app.api.dataset_access import load_dataset_frame
    _, frame = load_dataset_frame(db, user.id, dataset.id)

    new_frame, report = service.clean_feature(
        frame,
        operation=payload.operation,
        column=payload.column,
        **payload.parameters,
    )

    return FeatureCleaningResult(
        dataset_id=dataset.id,
        operation=payload.operation,
        column=payload.column,
        report=report,
    )


# --- Pipeline ---

@router.post("/pipeline/create", response_model=PipelineConfig)
def preprocessing_pipeline_create(
    user: CurrentUser,
    db: DbSession,
    name: str,
    description: str | None = None,
    target_column: str | None = None,
) -> PipelineConfig:
    """Create a new preprocessing pipeline configuration."""
    pipeline = service.create_pipeline(name)
    return PipelineConfig(
        pipeline_id=name,
        name=name,
        description=description or "Preprocessing pipeline",
        target_column=target_column,
        step_count=len(pipeline.steps),
        steps=[step.to_dict() for step in pipeline.steps],
    )


@router.post("/pipeline/add-step", response_model=PipelineStep)
def preprocessing_pipeline_add_step(
    user: CurrentUser,
    db: DbSession,
    pipeline_id: str,
    operation: str,
    column: str | list[str] | None = None,
    parameters: dict[str, Any] | None = None,
    step_id: str | None = None,
) -> PipelineStep:
    """Add a step to a preprocessing pipeline."""
    # For now, just create a new pipeline and add a step
    # In full implementation, pipeline would be persisted to DB
    pipeline = PreprocessingPipeline.from_dict({"steps": []})
    step = pipeline.add_step(operation, column, parameters, step_id)
    return PipelineStep(
        step_id=step.step_id,
        operation=step.operation,
        column=step.column,
        parameters=step.parameters,
        enabled=step.enabled,
    )


@router.post("/pipeline/execute", response_model=dict[str, Any])
def preprocessing_pipeline_execute(
    dataset_id: uuid.UUID,
    pipeline_config: dict[str, Any],
    user: CurrentUser,
    db: DbSession,
) -> dict[str, Any]:
    """Execute a preprocessing pipeline on a dataset."""

    dataset = db.scalar(
        select(Dataset).where(Dataset.id == dataset_id, Dataset.user_id == user.id)
    )
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")

    from app.api.dataset_access import load_dataset_frame
    _, frame = load_dataset_frame(db, user.id, dataset.id)

    pipeline = PreprocessingPipeline.from_dict(pipeline_config)
    new_frame, results = service.execute_pipeline(pipeline, frame)

    return {
        "dataset_id": dataset.id,
        "row_count_before": len(frame),
        "row_count_after": len(new_frame),
        "column_count_before": len(frame.columns),
        "column_count_after": len(new_frame.columns),
        "results": results,
    }


def _dataset_columns(frame):
    return [{"name": str(column), "data_type": str(dtype)} for column, dtype in zip(frame.columns, frame.dtypes, strict=True)]


def _version_number_for_name(name: str) -> int | None:
    return version_number_for_name(name)


def _next_version_number(db: DbSession, user_id: uuid.UUID, source_dataset_id: uuid.UUID) -> int:
    rows = list(db.scalars(select(PreprocessedDataset).where(
        PreprocessedDataset.user_id == user_id,
        PreprocessedDataset.source_dataset_id == source_dataset_id,
    )))
    max_n = 0
    for row in rows:
        n = _version_number_for_name(row.name) or 0
        if n > max_n:
            max_n = n
    return max_n + 1


def _preprocessed_to_read(
    row: PreprocessedDataset,
    *,
    active_version_id: uuid.UUID | None = None,
    latest_version_id: uuid.UUID | None = None,
) -> PreprocessedDatasetRead:
    return PreprocessedDatasetRead(
        id=row.id,
        source_dataset_id=row.source_dataset_id,
        name=row.name,
        file_size=row.file_size,
        row_count=row.row_count,
        column_count=row.column_count,
        columns=row.columns,
        preprocessing_config=row.preprocessing_config,
        created_at=row.created_at,
        version_number=_version_number_for_name(row.name),
        is_active=row.id == active_version_id,
        is_latest=row.id == latest_version_id,
    )


def _version_rows(db: DbSession, user_id: uuid.UUID, source_dataset_id: uuid.UUID) -> list[PreprocessedDataset]:
    rows = list(db.scalars(select(PreprocessedDataset).where(
        PreprocessedDataset.user_id == user_id,
        PreprocessedDataset.source_dataset_id == source_dataset_id,
    )))
    # Order by the persisted version number (falling back to creation time) so
    # rollback and "latest" are deterministic even within the same timestamp.
    rows.sort(key=lambda row: (_version_number_for_name(row.name) or 0, row.created_at), reverse=True)
    return rows


def _latest_version_id(rows: list[PreprocessedDataset]) -> uuid.UUID | None:
    if not rows:
        return None
    return max(rows, key=lambda row: (_version_number_for_name(row.name) or 0, row.created_at)).id


def _step_columns(column: str | list[str] | None) -> list[str]:
    """Normalize a step's ``column`` field to a list of column names."""
    if column is None:
        return []
    if isinstance(column, (list, tuple)):
        return [str(item) for item in column if item is not None and str(item) != ""]
    return [str(column)]


NUMERIC_ONLY_OPS = {"scale", "handle_outliers", "detect_outliers"}
CATEGORICAL_ONLY_OPS = {"onehot_encode", "label_encode", "ordinal_encode"}
TEXT_ONLY_OPS = {"trim_whitespace", "normalize_categorical"}
HIGH_CARDINALITY_THRESHOLD = 20


def _validate_duplicate_subset(frame, operation: str, parameters: dict[str, Any] | None) -> None:
    """Validate the optional comparison-column subset for duplicate removal.

    The frontend sends ``parameters.subset`` when the user limits duplicate
    detection to specific columns. The backend must validate those names rather
    than trusting the client, so an invalid payload returns a clear 400 instead
    of silently comparing every column.
    """
    if operation != "remove_duplicates":
        return
    raw = (parameters or {}).get("subset")
    if raw is None or raw == [] or raw == "":
        return
    if isinstance(raw, str):
        subset = [raw]
    elif isinstance(raw, (list, tuple)):
        subset = [str(item) for item in raw if item is not None and str(item) != ""]
    else:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Duplicate comparison columns must be provided as a list of column names.",
        )
    if not subset:
        return
    missing = [column for column in subset if column not in frame.columns]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Duplicate comparison column(s) not found: {', '.join(missing)}",
        )


def _validate_column_types(
    frame,
    operation: str,
    cols: list[str],
    parameters: dict[str, Any] | None = None,
) -> None:
    """Validate operation/column compatibility before execution.

    The frontend already filters column choices, but the API must not trust the
    client: numerical-only operations reject categorical columns, encoders
    reject numeric/datetime/identifier-like columns, text-cleaning operations
    reject non-text columns, and one-hot encoding requires explicit
    confirmation for high-cardinality columns so a single click cannot silently
    explode the dataset width.
    """
    parameters = parameters or {}
    row_count = len(frame)
    for col in cols:
        series = frame[col]
        dtype = str(series.dtype)
        is_numeric = pd.api.types.is_numeric_dtype(series)
        is_datetime = pd.api.types.is_datetime64_any_dtype(series)
        is_text = bool(
            pd.api.types.is_object_dtype(series)
            or pd.api.types.is_string_dtype(series)
        )
        unique_count = int(series.nunique(dropna=True))
        if operation in NUMERIC_ONLY_OPS and not is_numeric:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Column '{col}' is not numeric and cannot be used for {operation} (dtype: {dtype}).")
        identifier_like = (
            row_count >= 10
            and unique_count == row_count
            and (not is_numeric or bool(IDENTIFIER_NAME_PATTERN.search(col)))
        )
        if operation in TEXT_ONLY_OPS and not is_text:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Column '{col}' is not a text column and cannot be used for {operation} (dtype: {dtype}). Select a text/categorical column.",
            )
        if operation in CATEGORICAL_ONLY_OPS:
            if is_numeric or is_datetime:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Column '{col}' is not categorical and cannot be encoded (dtype: {dtype}). Select a categorical or boolean column.")
            if identifier_like:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Column '{col}' looks like a row identifier ({unique_count} unique values for {row_count} rows) and cannot be encoded as a categorical feature. Exclude it instead.")
        if operation == "scale" and identifier_like:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Column '{col}' looks like a row identifier ({unique_count} unique values for {row_count} rows) and is excluded from feature scaling.")
        if operation == "onehot_encode" and unique_count > HIGH_CARDINALITY_THRESHOLD and not parameters.get("allow_high_cardinality"):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Column '{col}' has {unique_count} unique categories; one-hot encoding would add "
                    f"{unique_count} columns. Choose label/ordinal encoding, skip the column, or resend with "
                    "parameters.allow_high_cardinality=true after confirming the column explosion."
                ),
            )


def _validate_steps(frame, steps):
    pipeline = PreprocessingPipeline()
    step_dicts: list[dict[str, Any]] = []
    for step in steps:
        if step.operation not in ALLOWED_OPERATIONS:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Unsupported operation: {step.operation}")
        cols = _step_columns(step.column)
        if step.operation in OPERATIONS_REQUIRING_COLUMN and not cols:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Column is required for operation: {step.operation}")
        missing_cols = [c for c in cols if c not in frame.columns]
        if missing_cols:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Column(s) not found: {', '.join(missing_cols)}")
        _validate_column_types(frame, step.operation, cols, step.parameters)
        _validate_duplicate_subset(frame, step.operation, step.parameters)
        pipeline.add_step(step.operation, step.column, step.parameters, step.step_id)
        step_dicts.append({
            "step_id": pipeline.steps[-1].step_id,
            "operation": step.operation,
            "column": step.column,
            "parameters": step.parameters,
            "enabled": getattr(step, "enabled", True),
        })
    return pipeline, step_dicts


def _execute_recipe(frame, ops):
    """Execute a list of operations (dicts) against a frame copy.

    Each op: {operation, column, parameters, step_id}. Validates columns exist
    and executes the pipeline deterministically. Returns (processed_frame, reports)
    where reports align with ops. Raises HTTPException 400 on execution failure
    so no partial/incomplete state is persisted.
    """
    pipeline = PreprocessingPipeline()
    for op in ops:
        operation = op["operation"]
        column = op.get("column")
        if operation not in ALLOWED_OPERATIONS:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Unsupported operation: {operation}")
        cols = _step_columns(column)
        if operation in OPERATIONS_REQUIRING_COLUMN and not cols:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Column is required for operation: {operation}")
        missing_cols = [c for c in cols if c not in frame.columns]
        if missing_cols:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Column(s) not found: {', '.join(missing_cols)}")
        _validate_column_types(frame, operation, cols, op.get("parameters", {}))
        _validate_duplicate_subset(frame, operation, op.get("parameters", {}))
        pipeline.add_step(operation, column, op.get("parameters", {}), op.get("step_id"))

    try:
        processed, reports = pipeline.execute(frame.copy(), feedback=True)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Preprocessing failed: {exc}") from exc
    return processed, reports


def _safe_preview_rows(frame, limit: int = 12):
    preview = frame.head(limit).copy()
    return [
        {str(k): (None if pd.isna(v) else (v.item() if hasattr(v, "item") else v)) for k, v in row.items()}
        for row in preview.to_dict(orient="records")
    ]


@router.post("/preview", response_model=PreviewPreprocessingResponse)
def preview_preprocessing(payload: PreviewPreprocessingRequest, user: CurrentUser, db: DbSession) -> PreviewPreprocessingResponse:
    source_dataset, frame = load_dataset_frame(db, user.id, payload.dataset_id)
    before_rows, before_cols = len(frame), len(frame.columns)
    if not payload.steps:
        return PreviewPreprocessingResponse(
            dataset_id=source_dataset.id,
            row_count_before=before_rows,
            row_count_after=before_rows,
            column_count_before=before_cols,
            column_count_after=before_cols,
            columns=_dataset_columns(frame),
            steps=[],
            preview_rows=_safe_preview_rows(frame),
        )
    pipeline, _ = _validate_steps(frame, payload.steps)
    try:
        processed, reports = pipeline.execute(frame, feedback=True)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Preprocessing failed: {exc}") from exc
    step_results = []
    for step, report in zip(payload.steps, reports, strict=False):
        rep = report if isinstance(report, dict) else {"result": report}
        step_results.append(PreviewStepResult(step_id=getattr(step, "step_id", None), operation=step.operation, column=step.column, parameters=step.parameters or {}, status="applied", report=rep))
    return PreviewPreprocessingResponse(
        dataset_id=source_dataset.id,
        row_count_before=before_rows,
        row_count_after=len(processed),
        column_count_before=before_cols,
        column_count_after=len(processed.columns),
        columns=_dataset_columns(processed),
        steps=step_results,
        preview_rows=_safe_preview_rows(processed),
    )



# --- Save / list / retrieve processed dataset versions ---

def _create_version_row(
    db: DbSession,
    user_id: uuid.UUID,
    source_dataset: Dataset,
    processed: pd.DataFrame,
    step_dicts: list[dict[str, Any]],
    reports: list[Any],
    before_rows: int,
    before_cols: int,
    name: str | None,
    notes: str | None,
    extra_config: dict[str, Any] | None = None,
) -> tuple[PreprocessedDataset, Path]:
    """Persist a processed frame as a new immutable version row + CSV file.

    The row is added to the session but not committed so callers can save a
    version atomically with related changes (for example a batch operation).
    Returns the row and the final path so callers can clean up on failure.
    """
    if len(processed.columns) == 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Preprocessing produced a dataset with no columns")

    version_number = _next_version_number(db, user_id, source_dataset.id)
    base_name = source_dataset.name.rsplit('.', 1)[0]
    resolved_name = name.strip() if name and name.strip() else f"{base_name}_preprocessed_v{version_number}.csv"
    if not resolved_name.lower().endswith('.csv'):
        resolved_name = f"{resolved_name}.csv"

    version_id = uuid.uuid4()
    storage_key = f"{user_id}/preprocessed/{source_dataset.id}_{version_id}.csv"
    target_path = settings.upload_dir / storage_key
    target_path.parent.mkdir(parents=True, exist_ok=True)

    config = {
        "source_dataset_id": str(source_dataset.id),
        "source_dataset_name": source_dataset.name,
        "version_number": version_number,
        "steps": step_dicts,
        "reports": reports,
        "notes": notes,
        "row_count_before": before_rows,
        "row_count_after": len(processed),
        "column_count_before": before_cols,
        "column_count_after": len(processed.columns),
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    if extra_config:
        config.update(extra_config)

    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(dir=target_path.parent, prefix='.pp-', delete=False) as tmp:
            tmp_path = Path(tmp.name)
        processed.to_csv(tmp_path, index=False)
        file_size = tmp_path.stat().st_size
        os.replace(tmp_path, target_path)
        tmp_path = None

        row = PreprocessedDataset(
            id=version_id,
            user_id=user_id,
            source_dataset_id=source_dataset.id,
            name=resolved_name,
            storage_key=storage_key,
            file_size=file_size,
            row_count=len(processed),
            column_count=len(processed.columns),
            columns=_dataset_columns(processed),
            preprocessing_config=config,
        )
        db.add(row)
        # datasets.active_preprocessed_version_id and
        # preprocessed_datasets.source_dataset_id reference each other, so the
        # new version row must exist before callers point the dataset at it.
        # Flushing here (not committing) preserves the caller's transaction
        # while avoiding a PostgreSQL foreign-key violation on the update.
        db.flush()
        return row, target_path
    except Exception:
        target_path.unlink(missing_ok=True)
        raise
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)


@router.post("/versions/save", response_model=PreprocessedDatasetRead, status_code=status.HTTP_201_CREATED)
def save_preprocessed_version(payload: SavePreprocessedVersionRequest, user: CurrentUser, db: DbSession) -> PreprocessedDatasetRead:
    source_dataset, frame = load_dataset_frame(db, user.id, payload.dataset_id)
    before_rows, before_cols = len(frame), len(frame.columns)

    pipeline, step_dicts = _validate_steps(frame, payload.steps)

    try:
        processed, reports = pipeline.execute(frame, feedback=True)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Preprocessing failed: {exc}") from exc

    target_path: Path | None = None
    try:
        row, target_path = _create_version_row(
            db, user.id, source_dataset, processed, step_dicts, reports,
            before_rows, before_cols, payload.name, payload.notes,
        )
        source_dataset.active_preprocessed_version_id = row.id
        db.commit()
        db.refresh(row)
        return _preprocessed_to_read(row, active_version_id=row.id, latest_version_id=row.id)
    except HTTPException:
        db.rollback()
        if target_path is not None:
            target_path.unlink(missing_ok=True)
        raise
    except (OSError, SQLAlchemyError) as error:
        db.rollback()
        if target_path is not None:
            target_path.unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Could not save the processed dataset") from error


@router.get("/versions/{source_dataset_id}", response_model=PreprocessedDatasetList)
def list_preprocessed_versions(source_dataset_id: uuid.UUID, user: CurrentUser, db: DbSession) -> PreprocessedDatasetList:
    dataset = get_owned_dataset(db, user.id, source_dataset_id)
    rows = _version_rows(db, user.id, source_dataset_id)
    latest_id = _latest_version_id(rows)
    active_id = dataset.active_preprocessed_version_id
    items = [_preprocessed_to_read(row, active_version_id=active_id, latest_version_id=latest_id) for row in rows]
    return PreprocessedDatasetList(items=items, count=len(items), active_version_id=active_id)


@router.get("/versions/detail/{version_id}", response_model=PreprocessedDatasetRead)
def get_preprocessed_version(version_id: uuid.UUID, user: CurrentUser, db: DbSession) -> PreprocessedDatasetRead:
    row = get_owned_preprocessed_dataset(db, user.id, version_id)
    dataset = get_owned_dataset(db, user.id, row.source_dataset_id)
    rows = _version_rows(db, user.id, row.source_dataset_id)
    return _preprocessed_to_read(
        row,
        active_version_id=dataset.active_preprocessed_version_id,
        latest_version_id=_latest_version_id(rows),
    )


@router.get("/versions/{version_id}/file", response_class=FileResponse, response_model=None)
def download_preprocessed_version(version_id: uuid.UUID, user: CurrentUser, db: DbSession) -> FileResponse:
    row = get_owned_preprocessed_dataset(db, user.id, version_id)
    path = settings.upload_dir / row.storage_key
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Processed dataset file is unavailable")
    return FileResponse(path, media_type="text/csv", filename=row.name, headers={"Cache-Control": "private, no-store"})


@router.post("/versions/{version_id}/restore", response_model=PreprocessedDatasetRead)
def restore_preprocessed_version(version_id: uuid.UUID, payload: RestoreVersionRequest, user: CurrentUser, db: DbSession) -> PreprocessedDatasetRead:
    """Activate an existing saved version without copying or duplicating data.

    Restoring is a pointer change on the original dataset: the selected version
    becomes active, while every saved version and the original CSV stay intact.
    """
    source_version = get_owned_preprocessed_dataset(db, user.id, version_id)
    source_dataset = get_owned_dataset(db, user.id, source_version.source_dataset_id)
    path = settings.upload_dir / source_version.storage_key
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Processed dataset file is unavailable")

    source_dataset.active_preprocessed_version_id = source_version.id
    rows = _version_rows(db, user.id, source_dataset.id)
    source_version.preprocessing_config = {
        **(source_version.preprocessing_config or {}),
        "notes": payload.notes if payload.notes is not None else (source_version.preprocessing_config or {}).get("notes"),
        "last_restored_at": datetime.now(timezone.utc).isoformat(),
    }
    db.commit()
    db.refresh(source_version)
    return _preprocessed_to_read(
        source_version,
        active_version_id=source_version.id,
        latest_version_id=_latest_version_id(rows),
    )


@router.post("/versions/{source_dataset_id}/rollback", response_model=PreprocessedDatasetRead)
def rollback_preprocessed_version(
    source_dataset_id: uuid.UUID,
    payload: RollbackVersionRequest,
    user: CurrentUser,
    db: DbSession,
) -> PreprocessedDatasetRead:
    """Roll the active dataset pointer back to an earlier saved version.

    Later versions are kept as immutable history (nothing is deleted or
    rewritten). Without an explicit target, the version immediately before the
    currently active one is selected.
    """
    dataset = get_owned_dataset(db, user.id, source_dataset_id)
    rows = list(reversed(_version_rows(db, user.id, source_dataset_id)))  # oldest -> newest
    if not rows:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No processed versions exist to roll back to")

    if payload.target_version_id is not None:
        target = next((row for row in rows if row.id == payload.target_version_id), None)
        if target is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Target version not found for this dataset")
    else:
        active_id = dataset.active_preprocessed_version_id
        if active_id is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No active version to roll back from; restore a version first")
        active_index = next((index for index, row in enumerate(rows) if row.id == active_id), None)
        if active_index is None or active_index == 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No earlier version is available to roll back to")
        target = rows[active_index - 1]

    path = settings.upload_dir / target.storage_key
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Processed dataset file is unavailable")

    dataset.active_preprocessed_version_id = target.id
    target.preprocessing_config = {
        **(target.preprocessing_config or {}),
        "notes": payload.notes if payload.notes is not None else (target.preprocessing_config or {}).get("notes"),
        "last_rolled_back_at": datetime.now(timezone.utc).isoformat(),
    }
    db.commit()
    db.refresh(target)
    return _preprocessed_to_read(
        target,
        active_version_id=target.id,
        latest_version_id=_latest_version_id(rows),
    )



# --- Export ---

@router.get("/export/{dataset_id}")
def preprocessing_export_dataset(
    dataset_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
) -> Response:
    """Export a processed dataset as CSV bytes."""
    preprocessed = get_owned_preprocessed_dataset(db, user.id, dataset_id)
    file_path = settings.upload_dir / preprocessed.storage_key
    if not file_path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Processed file not found")
    return FileResponse(
        file_path,
        media_type="text/csv",
        filename=preprocessed.name,
        headers={"Content-Disposition": f'attachment; filename="{preprocessed.name}"'},
    )


def _session_to_read(row: PreprocessingSession) -> PreprocessingSessionRead:
    return PreprocessingSessionRead(
        id=row.id,
        source_dataset_id=row.source_dataset_id,
        active_steps=row.active_steps or [],
        undone_steps=row.undone_steps or [],
        history=row.history or [],
        current_cursor_index=row.current_cursor_index,
        operations=[
            PreprocessingOperationRead.model_validate(op) for op in (row.operations or [])
        ],
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _working_state(db: DbSession, session: PreprocessingSession, source_dataset, frame):
    """Compute the current working dataset state from in-effect operations.

    In-effect operations are those with status 'applied'/'reapplied' and
    order_index <= current_cursor_index, executed in order_index order.
    Returns (processed_frame, per_op_reports_with_meta).
    """
    ops = [
        op for op in (session.operations or [])
        if op.status in ("applied", "reapplied") and op.order_index <= session.current_cursor_index
    ]
    ops.sort(key=lambda o: o.order_index)
    if not ops:
        return frame, []
    op_dicts = [
        {
            "operation": op.operation,
            "column": op.column,
            "parameters": op.parameters or {},
            "step_id": op.step_id,
        }
        for op in ops
    ]
    processed, reports = _execute_recipe(frame, op_dicts)
    return processed, list(zip(ops, reports))


@router.get("/sessions/{dataset_id}", response_model=PreprocessingSessionRead)
def get_preprocessing_session(dataset_id: uuid.UUID, user: CurrentUser, db: DbSession) -> PreprocessingSessionRead:
    get_owned_dataset(db, user.id, dataset_id)
    row = db.scalar(
        select(PreprocessingSession)
        .where(PreprocessingSession.user_id == user.id, PreprocessingSession.source_dataset_id == dataset_id)
    )
    if row is None:
        row = PreprocessingSession(
            user_id=user.id,
            source_dataset_id=dataset_id,
            active_steps=[],
            undone_steps=[],
            history=[],
            current_cursor_index=-1,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return _session_to_read(row)


@router.put("/sessions/{dataset_id}", response_model=PreprocessingSessionRead)
def put_preprocessing_session(dataset_id: uuid.UUID, payload: PreprocessingSessionState, user: CurrentUser, db: DbSession) -> PreprocessingSessionRead:
    if payload.dataset_id != dataset_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Dataset id mismatch")
    get_owned_dataset(db, user.id, dataset_id)
    _, frame = load_dataset_frame(db, user.id, dataset_id)
    _validate_steps(frame, payload.active_steps)
    row = db.scalar(
        select(PreprocessingSession).where(
            PreprocessingSession.user_id == user.id, PreprocessingSession.source_dataset_id == dataset_id
        )
    )
    if row is None:
        row = PreprocessingSession(user_id=user.id, source_dataset_id=dataset_id)
        db.add(row)
    row.active_steps = [s.model_dump() for s in payload.active_steps]
    row.undone_steps = [s.model_dump() for s in payload.undone_steps]
    row.history = payload.history[-500:]
    db.commit()
    db.refresh(row)
    return _session_to_read(row)


@router.post("/sessions/{dataset_id}/apply", response_model=ApplyOperationResponse, status_code=status.HTTP_201_CREATED)
def apply_operation(dataset_id: uuid.UUID, payload: ApplyOperationRequest, user: CurrentUser, db: DbSession) -> ApplyOperationResponse:
    """Apply one preprocessing operation to the current working state.

    Truncates any redo buffer (operations beyond the cursor), appends the new
    operation, executes the full in-effect recipe against the source dataset,
    persists the operation row, and advances the cursor. The original dataset
    and saved versions are never modified.
    """
    get_owned_dataset(db, user.id, dataset_id)
    _, frame = load_dataset_frame(db, user.id, dataset_id)

    row = db.scalar(
        select(PreprocessingSession).where(
            PreprocessingSession.user_id == user.id, PreprocessingSession.source_dataset_id == dataset_id
        )
    )
    if row is None:
        row = PreprocessingSession(
            user_id=user.id,
            source_dataset_id=dataset_id,
            active_steps=[],
            undone_steps=[],
            history=[],
            current_cursor_index=-1,
        )
        db.add(row)
        db.flush()

    cursor = row.current_cursor_index
    # Compute before-state by executing everything up to the cursor. This is
    # done before touching the redo buffer so an idempotent retry (same
    # step_id) cannot destroy undo/redo state.
    before_ops = [
        op for op in (row.operations or [])
        if op.status in ("applied", "reapplied") and op.order_index <= cursor
    ]
    before_ops.sort(key=lambda o: o.order_index)
    before_frame = frame
    if before_ops:
        before_dicts = [
            {"operation": o.operation, "column": o.column, "parameters": o.parameters or {}, "step_id": o.step_id}
            for o in before_ops
        ]
        try:
            before_frame, _ = _execute_recipe(frame.copy(), before_dicts)
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Preprocessing failed: {exc}") from exc
    before_rows, before_cols = len(before_frame), len(before_frame.columns)

    # Idempotent retry: the same step_id already applied at/below the cursor is
    # returned as-is instead of being applied twice (prevents duplicate history
    # entries and duplicate encoded columns on double-submit).
    existing = next((op for op in before_ops if op.step_id == payload.step_id), None)
    if existing is not None:
        return ApplyOperationResponse(
            operation_id=existing.id,
            step_id=existing.step_id,
            operation=existing.operation,
            column=existing.column,
            status=existing.status,
            order_index=existing.order_index,
            rows_before=existing.rows_before,
            cols_before=existing.cols_before,
            rows_after=existing.rows_after,
            cols_after=existing.cols_after,
            report=existing.report,
            cursor_index=cursor,
            working_row_count=len(before_frame),
            working_column_count=len(before_frame.columns),
        )

    # A genuinely new operation discards the redo buffer beyond the cursor.
    db.execute(
        delete(PreprocessingOperation).where(
            PreprocessingOperation.session_id == row.id,
            PreprocessingOperation.order_index > cursor,
        )
    )
    next_index = cursor + 1

    # Validate + apply the new operation on top of the before-state.
    op_dict = {
        "operation": payload.operation,
        "column": payload.column,
        "parameters": payload.parameters or {},
        "step_id": payload.step_id,
    }
    try:
        after_frame, reports = _execute_recipe(before_frame.copy(), [op_dict])
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Preprocessing failed: {exc}") from exc

    op_report = reports[0] if reports else {}
    op_row = PreprocessingOperation(
        user_id=user.id,
        source_dataset_id=dataset_id,
        session_id=row.id,
        operation=payload.operation,
        column=payload.column,
        parameters=payload.parameters or {},
        step_id=payload.step_id,
        order_index=next_index,
        status="applied",
        rows_before=before_rows,
        cols_before=before_cols,
        rows_after=len(after_frame),
        cols_after=len(after_frame.columns),
        report=op_report if isinstance(op_report, dict) else {"result": op_report},
    )
    db.add(op_row)
    row.current_cursor_index = next_index
    row.active_steps = [
        {"operation": o.operation, "column": o.column, "parameters": o.parameters or {}, "step_id": o.step_id}
        for o in sorted(before_ops + [op_row], key=lambda x: x.order_index) if o.status in ("applied", "reapplied")
    ][:200]
    row.undone_steps = []
    row.history = ((row.history or []) + [
        {
            "action": "Operation applied",
            "operation": payload.operation,
            "columns": payload.column or "dataset",
            "details": json.dumps(payload.parameters or {}),
            "status": "applied",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "rowsBefore": before_rows,
            "rowsAfter": len(after_frame),
            "colsBefore": before_cols,
            "colsAfter": len(after_frame.columns),
        }
    ])[-500:]
    db.commit()
    db.refresh(row)
    db.refresh(op_row)
    return ApplyOperationResponse(
        operation_id=op_row.id,
        step_id=op_row.step_id,
        operation=op_row.operation,
        column=op_row.column,
        status=op_row.status,
        order_index=op_row.order_index,
        rows_before=op_row.rows_before,
        cols_before=op_row.cols_before,
        rows_after=op_row.rows_after,
        cols_after=op_row.cols_after,
        report=op_row.report,
        cursor_index=row.current_cursor_index,
        working_row_count=len(after_frame),
        working_column_count=len(after_frame.columns),
    )


@router.post("/sessions/{dataset_id}/apply-batch", response_model=ApplyBatchResponse, status_code=status.HTTP_201_CREATED)
def apply_operations_batch(
    dataset_id: uuid.UUID,
    payload: ApplyBatchRequest,
    user: CurrentUser,
    db: DbSession,
) -> ApplyBatchResponse:
    """Apply several preprocessing steps atomically to the working session.

    The whole batch either succeeds or leaves the session untouched. Each step is
    recorded as an ordered operation (so undo/redo still works), and the final
    working state can be persisted as one new dataset version.
    """
    if payload.dataset_id != dataset_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Dataset id mismatch")
    source_dataset, frame = load_dataset_frame(db, user.id, dataset_id)

    row = db.scalar(
        select(PreprocessingSession).where(
            PreprocessingSession.user_id == user.id, PreprocessingSession.source_dataset_id == dataset_id
        )
    )
    if row is None:
        row = PreprocessingSession(
            user_id=user.id,
            source_dataset_id=dataset_id,
            active_steps=[],
            undone_steps=[],
            history=[],
            current_cursor_index=-1,
        )
        db.add(row)
        db.flush()

    cursor = row.current_cursor_index
    # A new operation always discards the redo buffer beyond the cursor.
    db.execute(
        delete(PreprocessingOperation).where(
            PreprocessingOperation.session_id == row.id,
            PreprocessingOperation.order_index > cursor,
        )
    )
    before_ops = [
        op for op in (row.operations or [])
        if op.status in ("applied", "reapplied") and op.order_index <= cursor
    ]
    before_ops.sort(key=lambda o: o.order_index)
    before_dicts = [
        {"operation": o.operation, "column": o.column, "parameters": o.parameters or {}, "step_id": o.step_id}
        for o in before_ops
    ]
    existing_step_ids = {str(o.step_id) for o in before_ops if o.step_id}

    before_frame = frame
    if before_dicts:
        before_frame, _ = _execute_recipe(frame.copy(), before_dicts)
    rows_before, cols_before = len(before_frame), len(before_frame.columns)

    # Execute the steps in order in memory before persisting anything. A step
    # that fails does not abort the rest of the batch: the failure is reported
    # per step and only successful steps are recorded, so the session and any
    # saved version contain exactly the transformations that succeeded.
    running = before_frame
    results: list[BatchStepResult] = []
    new_dicts: list[dict[str, Any]] = []
    seen_step_ids: set[str] = set()
    for step in payload.steps:
        step_id = step.step_id or str(uuid.uuid4())
        # A step that is already in effect in this session must not run twice.
        # The frontend reuses deterministic step ids for recommended fixes, so
        # a repeated submit (or a retry after a timeout) is a safe no-op.
        if step_id in existing_step_ids:
            results.append(BatchStepResult(
                step_id=step_id,
                operation=step.operation,
                column=step.column,
                parameters=step.parameters or {},
                rows_before=len(running),
                cols_before=len(running.columns),
                rows_after=len(running),
                cols_after=len(running.columns),
                status="skipped",
                error="This step is already applied in the current session; skipped to prevent duplicate execution.",
            ))
            seen_step_ids.add(step_id)
            continue
        # Duplicate step_id inside the same batch is treated as a safe no-op
        # so a retried/double-submitted request cannot reapply the same work.
        if step_id in seen_step_ids:
            results.append(BatchStepResult(
                step_id=step_id,
                operation=step.operation,
                column=step.column,
                parameters=step.parameters or {},
                rows_before=len(running),
                cols_before=len(running.columns),
                rows_after=len(running),
                cols_after=len(running.columns),
                status="skipped",
                error="Duplicate step_id in batch; skipped to prevent reapplying the same operation.",
            ))
            continue
        seen_step_ids.add(step_id)
        op_dict = {
            "operation": step.operation,
            "column": step.column,
            "parameters": step.parameters or {},
            "step_id": step_id,
        }
        step_before_rows, step_before_cols = len(running), len(running.columns)
        try:
            candidate, step_reports = _execute_recipe(running.copy(), [op_dict])
        except HTTPException as exc:
            results.append(BatchStepResult(
                step_id=step_id,
                operation=step.operation,
                column=step.column,
                parameters=step.parameters or {},
                rows_before=step_before_rows,
                cols_before=step_before_cols,
                rows_after=step_before_rows,
                cols_after=step_before_cols,
                status="failed",
                error=str(exc.detail),
            ))
            continue
        except Exception as exc:  # pragma: no cover - defensive
            results.append(BatchStepResult(
                step_id=step_id,
                operation=step.operation,
                column=step.column,
                parameters=step.parameters or {},
                rows_before=step_before_rows,
                cols_before=step_before_cols,
                rows_after=step_before_rows,
                cols_after=step_before_cols,
                status="failed",
                error=f"Preprocessing failed: {exc}",
            ))
            continue
        running = candidate
        report = step_reports[0] if step_reports else {}
        results.append(BatchStepResult(
            step_id=step_id,
            operation=step.operation,
            column=step.column,
            parameters=step.parameters or {},
            rows_before=step_before_rows,
            cols_before=step_before_cols,
            rows_after=len(running),
            cols_after=len(running.columns),
            status="applied",
            report=report if isinstance(report, dict) else {"result": report},
        ))
        new_dicts.append(op_dict)

    after_frame = running
    failed_count = sum(1 for result in results if result.status == "failed")
    all_dicts = before_dicts + new_dicts

    if not new_dicts:
        # Nothing succeeded: leave the session exactly as it was and report the
        # failures to the caller without saving an empty version.
        db.rollback()
        return ApplyBatchResponse(
            dataset_id=dataset_id,
            operations=results,
            rows_before=rows_before,
            cols_before=cols_before,
            rows_after=rows_before,
            cols_after=cols_before,
            applied_count=0,
            failed_count=failed_count,
            cursor_index=cursor,
            working_row_count=rows_before,
            working_column_count=cols_before,
            version=None,
        )

    # Reports for the full recipe make the saved version self-describing.
    full_reports: list[Any] = []
    if all_dicts:
        _, full_reports = _execute_recipe(frame.copy(), all_dicts)

    next_index = cursor + 1
    history_entries: list[dict[str, Any]] = []
    now = datetime.now(timezone.utc).isoformat()
    applied_results = [result for result in results if result.status == "applied"]
    for result, op_dict in zip(applied_results, new_dicts):
        op_row = PreprocessingOperation(
            user_id=user.id,
            source_dataset_id=dataset_id,
            session_id=row.id,
            operation=result.operation,
            column=result.column,
            parameters=result.parameters,
            step_id=result.step_id,
            order_index=next_index,
            status="applied",
            rows_before=result.rows_before,
            cols_before=result.cols_before,
            rows_after=result.rows_after,
            cols_after=result.cols_after,
            report=result.report,
        )
        db.add(op_row)
        history_entries.append({
            "action": "Operation applied",
            "operation": result.operation,
            "columns": result.column or "dataset",
            "details": json.dumps(result.parameters or {}),
            "status": "applied",
            "timestamp": now,
            "rowsBefore": result.rows_before,
            "rowsAfter": result.rows_after,
            "colsBefore": result.cols_before,
            "colsAfter": result.cols_after,
            "batch": True,
        })
        next_index += 1

    for result in results:
        if result.status != "failed":
            continue
        history_entries.append({
            "action": "Operation failed",
            "operation": result.operation,
            "columns": result.column or "dataset",
            "details": result.error or "Preprocessing failed",
            "status": "failed",
            "timestamp": now,
            "rowsBefore": result.rows_before,
            "rowsAfter": result.rows_after,
            "colsBefore": result.cols_before,
            "colsAfter": result.cols_after,
            "batch": True,
        })

    row.current_cursor_index = cursor + len(new_dicts)
    row.active_steps = all_dicts[:200]
    row.undone_steps = []
    row.history = ((row.history or []) + history_entries)[-500:]

    version_read: PreprocessedDatasetRead | None = None
    target_path: Path | None = None
    try:
        if payload.save_version:
            version_row, target_path = _create_version_row(
                db, user.id, source_dataset, after_frame, all_dicts, full_reports,
                len(frame), len(frame.columns), payload.name, payload.notes,
            )
            source_dataset.active_preprocessed_version_id = version_row.id
            db.flush()
            version_read = _preprocessed_to_read(
                version_row,
                active_version_id=version_row.id,
                latest_version_id=version_row.id,
            )
        db.commit()
    except HTTPException:
        db.rollback()
        if target_path is not None:
            target_path.unlink(missing_ok=True)
        raise
    except (OSError, SQLAlchemyError) as error:
        db.rollback()
        if target_path is not None:
            target_path.unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Could not apply the preprocessing batch") from error

    db.refresh(row)
    return ApplyBatchResponse(
        dataset_id=dataset_id,
        operations=results,
        rows_before=rows_before,
        cols_before=cols_before,
        rows_after=len(after_frame),
        cols_after=len(after_frame.columns),
        applied_count=len(applied_results),
        failed_count=failed_count,
        cursor_index=row.current_cursor_index,
        working_row_count=len(after_frame),
        working_column_count=len(after_frame.columns),
        version=version_read,
    )


@router.post("/sessions/{dataset_id}/undo", response_model=UndoRedoResponse)
def undo_operation(dataset_id: uuid.UUID, user: CurrentUser, db: DbSession) -> UndoRedoResponse:
    """Move the cursor back one step: mark the most recent in-effect operation undone."""
    get_owned_dataset(db, user.id, dataset_id)
    row = db.scalar(
        select(PreprocessingSession).where(
            PreprocessingSession.user_id == user.id, PreprocessingSession.source_dataset_id == dataset_id
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nothing to undo")
    # Find the most recent in-effect operation at/below cursor.
    target = None
    for op in sorted((row.operations or []), key=lambda o: o.order_index, reverse=True):
        if op.order_index <= row.current_cursor_index and op.status in ("applied", "reapplied"):
            target = op
            break
    if target is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nothing to undo")

    target.status = "undone"
    target.undone_at = datetime.now(timezone.utc)
    row.current_cursor_index = target.order_index - 1

    # Recompute working state after undo.
    _, frame = load_dataset_frame(db, user.id, dataset_id)
    processed, _ = _working_state(db, row, None, frame)
    row.history = ((row.history or []) + [
        {
            "action": "Operation undone",
            "operation": target.operation,
            "columns": target.column if target.column else "dataset",
            "details": json.dumps(target.parameters or {}),
            "status": "undone",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "rowsBefore": target.rows_before,
            "rowsAfter": len(processed),
            "colsBefore": target.cols_before,
            "colsAfter": len(processed.columns),
        }
    ])[-500:]
    db.commit()
    db.refresh(row)
    db.refresh(target)
    return UndoRedoResponse(
        step_id=target.step_id,
        operation=target.operation,
        column=target.column,
        status=target.status,
        order_index=target.order_index,
        cursor_index=row.current_cursor_index,
        working_row_count=len(processed),
        working_column_count=len(processed.columns),
    )


@router.post("/sessions/{dataset_id}/redo", response_model=UndoRedoResponse)
def redo_operation(dataset_id: uuid.UUID, user: CurrentUser, db: DbSession) -> UndoRedoResponse:
    """Move the cursor forward one step: mark the next undone operation reapplied."""
    get_owned_dataset(db, user.id, dataset_id)
    row = db.scalar(
        select(PreprocessingSession).where(
            PreprocessingSession.user_id == user.id, PreprocessingSession.source_dataset_id == dataset_id
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nothing to redo")
    # Find the next undone operation after the cursor.
    target = None
    for op in sorted((row.operations or []), key=lambda o: o.order_index):
        if op.order_index > row.current_cursor_index and op.status == "undone":
            target = op
            break
    if target is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nothing to redo")

    target.status = "reapplied"
    target.reapplied_at = datetime.now(timezone.utc)
    row.current_cursor_index = target.order_index

    _, frame = load_dataset_frame(db, user.id, dataset_id)
    processed, _ = _working_state(db, row, None, frame)
    row.history = ((row.history or []) + [
        {
            "action": "Operation reapplied",
            "operation": target.operation,
            "columns": target.column if target.column else "dataset",
            "details": json.dumps(target.parameters or {}),
            "status": "reapplied",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "rowsBefore": target.rows_before,
            "rowsAfter": len(processed),
            "colsBefore": target.cols_before,
            "colsAfter": len(processed.columns),
        }
    ])[-500:]
    db.commit()
    db.refresh(row)
    db.refresh(target)
    return UndoRedoResponse(
        step_id=target.step_id,
        operation=target.operation,
        column=target.column,
        status=target.status,
        order_index=target.order_index,
        cursor_index=row.current_cursor_index,
        working_row_count=len(processed),
        working_column_count=len(processed.columns),
    )


@router.get("/sessions/{dataset_id}/profile", response_model=ProfileResponse)
def session_profile(dataset_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ProfileResponse:
    """Profile the current working state of a preprocessing session.

    Issue detection and recommendations therefore reflect every applied,
    undone, or redone operation automatically.
    """
    source_dataset, frame = load_dataset_frame(db, user.id, dataset_id)
    row = db.scalar(
        select(PreprocessingSession).where(
            PreprocessingSession.user_id == user.id, PreprocessingSession.source_dataset_id == dataset_id
        )
    )
    if row is None:
        return _profile_response(source_dataset.id, source_dataset.name, frame)
    in_effect = [
        op for op in (row.operations or [])
        if op.status in ("applied", "reapplied") and op.order_index <= row.current_cursor_index
    ]
    processed, _ = _working_state(db, row, source_dataset, frame)
    name = source_dataset.name if not in_effect else f"{source_dataset.name} (working session)"
    return _profile_response(source_dataset.id, name, processed)


@router.get("/sessions/{dataset_id}/preview", response_model=SessionPreviewResponse)
def session_preview(dataset_id: uuid.UUID, user: CurrentUser, db: DbSession) -> SessionPreviewResponse:
    """Return the current working dataset state preview (side-by-side source vs working)."""
    get_owned_dataset(db, user.id, dataset_id)
    source_dataset, frame = load_dataset_frame(db, user.id, dataset_id)
    row = db.scalar(
        select(PreprocessingSession).where(
            PreprocessingSession.user_id == user.id, PreprocessingSession.source_dataset_id == dataset_id
        )
    )
    if row is None:
        row = PreprocessingSession(
            user_id=user.id,
            source_dataset_id=dataset_id,
            active_steps=[],
            undone_steps=[],
            history=[],
            current_cursor_index=-1,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    processed, _ = _working_state(db, row, source_dataset, frame)
    applied_count = sum(
        1 for op in (row.operations or [])
        if op.status in ("applied", "reapplied") and op.order_index <= row.current_cursor_index
    )
    return SessionPreviewResponse(
        dataset_id=source_dataset.id,
        working_row_count=len(processed),
        working_column_count=len(processed.columns),
        cursor_index=row.current_cursor_index,
        applied_count=applied_count,
        columns=_dataset_columns(processed),
        preview_rows=_safe_preview_rows(processed),
    )


@router.post("/sessions/{dataset_id}/reset", response_model=PreprocessingSessionRead)
def reset_preprocessing_session(dataset_id: uuid.UUID, user: CurrentUser, db: DbSession) -> PreprocessingSessionRead:
    """Reset the working session to the original dataset state.

    Clears all operations and the cursor. Original dataset and saved versions
    are never modified.
    """
    get_owned_dataset(db, user.id, dataset_id)
    row = db.scalar(
        select(PreprocessingSession).where(
            PreprocessingSession.user_id == user.id, PreprocessingSession.source_dataset_id == dataset_id
        )
    )
    if row is None:
        row = PreprocessingSession(
            user_id=user.id,
            source_dataset_id=dataset_id,
            active_steps=[],
            undone_steps=[],
            history=[],
            current_cursor_index=-1,
        )
        db.add(row)
    else:
        db.execute(delete(PreprocessingOperation).where(PreprocessingOperation.session_id == row.id))
        row.active_steps = []
        row.undone_steps = []
        row.current_cursor_index = -1
        row.history = ((row.history or []) + [
            {
                "action": "Session reset to original dataset",
                "status": "info",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "details": "All operations cleared; original dataset unchanged.",
            }
        ])[-500:]
    db.commit()
    db.refresh(row)
    return _session_to_read(row)


# --- Preprocessing job lifecycle ---

@router.post("/jobs", response_model=PreprocessingJobRead, status_code=status.HTTP_201_CREATED)
def create_preprocessing_job(payload: PreprocessingJobCreate, user: CurrentUser, db: DbSession) -> PreprocessingJobRead:
    """Create a preprocessing job for an owned dataset."""
    dataset = get_owned_dataset(db, user.id, payload.dataset_id)
    job = PreprocessingJob(
        user_id=user.id,
        dataset_id=dataset.id,
        source_version_id=None,
        mode=payload.mode,
        status="queued",
        progress_percentage=0,
        current_operation=None,
        completed_operations={},
        pending_operations={},
        execution_logs={},
        cancellation_state="active",
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return PreprocessingJobRead.model_validate(job)


@router.get("/jobs", response_model=PreprocessingJobList)
def list_preprocessing_jobs(user: CurrentUser, db: DbSession) -> PreprocessingJobList:
    """List preprocessing jobs owned by the authenticated user."""
    rows = list(db.scalars(select(PreprocessingJob).where(PreprocessingJob.user_id == user.id).order_by(PreprocessingJob.start_time.desc())))
    return PreprocessingJobList(items=[PreprocessingJobRead.model_validate(r) for r in rows], count=len(rows))


@router.get("/jobs/{job_id}", response_model=PreprocessingJobRead)
def get_preprocessing_job(job_id: uuid.UUID, user: CurrentUser, db: DbSession) -> PreprocessingJobRead:
    """Get a preprocessing job owned by the authenticated user."""
    job = db.scalar(select(PreprocessingJob).where(PreprocessingJob.id == job_id, PreprocessingJob.user_id == user.id))
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Preprocessing job not found")
    return PreprocessingJobRead.model_validate(job)


@router.post("/jobs/{job_id}/cancel", response_model=PreprocessingJobRead)
def cancel_preprocessing_job(job_id: uuid.UUID, user: CurrentUser, db: DbSession) -> PreprocessingJobRead:
    """Cancel a queued or running preprocessing job."""
    job = db.scalar(select(PreprocessingJob).where(PreprocessingJob.id == job_id, PreprocessingJob.user_id == user.id))
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Preprocessing job not found")
    if job.status not in ("queued", "running"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Cannot cancel a {job.status} job")
    job.status = "cancelled"
    job.cancellation_state = "cancelled"
    job.end_time = datetime.now(timezone.utc)
    db.commit()
    db.refresh(job)
    return PreprocessingJobRead.model_validate(job)


@router.post("/jobs/{job_id}/retry", response_model=PreprocessingJobRead)
def retry_preprocessing_job(job_id: uuid.UUID, user: CurrentUser, db: DbSession) -> PreprocessingJobRead:
    """Retry a failed or cancelled preprocessing job."""
    job = db.scalar(select(PreprocessingJob).where(PreprocessingJob.id == job_id, PreprocessingJob.user_id == user.id))
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Preprocessing job not found")
    if job.status not in ("failed", "cancelled"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Cannot retry a {job.status} job")
    job.status = "queued"
    job.cancellation_state = "active"
    job.error_details = None
    job.end_time = None
    job.elapsed_time = None
    job.progress_percentage = 0
    db.commit()
    db.refresh(job)
    return PreprocessingJobRead.model_validate(job)
