"""Authenticated, read-only visualization endpoints.

Visualization is independent of training: each request loads either the
authenticated user's original CSV or an explicitly selected saved processed
version, computes chart data in memory, and returns JSON. No visualization
records are persisted and no stored file is ever modified. There is no silent
fallback from a requested processed version to the original dataset.
"""

import uuid

from fastapi import APIRouter, HTTPException, status

from app.api.dataset_access import load_visualization_frame, version_number_for_name
from app.api.dependencies import CurrentUser, DbSession
from app.schemas import VisualizationColumns, VisualizationRequest, VisualizationResult
from ml_engine.data.visualization import VisualizationConfigError, build_visualization, profile_columns

router = APIRouter(prefix="/visualizations", tags=["visualizations"])


@router.get("/columns/{dataset_id}", response_model=VisualizationColumns)
def get_visualization_columns(
    dataset_id: uuid.UUID,
    user: CurrentUser,
    db: DbSession,
    version_id: uuid.UUID | None = None,
) -> VisualizationColumns:
    dataset, version, frame, is_active = load_visualization_frame(db, user.id, dataset_id, version_id)
    try:
        columns = profile_columns(frame)
    except VisualizationConfigError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from None
    return VisualizationColumns(
        dataset_id=dataset.id,
        dataset_name=version.name if version is not None else dataset.name,
        row_count=int(len(frame)),
        column_count=int(len(frame.columns)),
        columns=columns,
        version_id=version.id if version is not None else None,
        version_number=version_number_for_name(version.name) if version is not None else None,
        is_active_version=is_active,
    )


@router.post("/generate", response_model=VisualizationResult)
def generate_visualization(
    payload: VisualizationRequest,
    user: CurrentUser,
    db: DbSession,
) -> VisualizationResult:
    _, _, frame, _ = load_visualization_frame(db, user.id, payload.dataset_id, payload.version_id)
    try:
        result = build_visualization(frame, payload.model_dump())
    except VisualizationConfigError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from None
    return VisualizationResult.model_validate(result)
