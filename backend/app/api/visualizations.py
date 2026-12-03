"""Authenticated, read-only visualization endpoints.

Visualization is independent of training: each request loads the authenticated
user's stored original CSV, computes chart data in memory, and returns JSON.
No visualization records are persisted and the original file is never modified.
"""

import uuid

from fastapi import APIRouter, HTTPException, status

from app.api.dataset_access import load_dataset_frame
from app.api.dependencies import CurrentUser, DbSession
from app.schemas import VisualizationColumns, VisualizationRequest, VisualizationResult
from ml_engine.data.visualization import VisualizationConfigError, build_visualization, profile_columns

router = APIRouter(prefix="/visualizations", tags=["visualizations"])


@router.get("/columns/{dataset_id}", response_model=VisualizationColumns)
def get_visualization_columns(dataset_id: uuid.UUID, user: CurrentUser, db: DbSession) -> VisualizationColumns:
    dataset, frame = load_dataset_frame(db, user.id, dataset_id)
    try:
        columns = profile_columns(frame)
    except VisualizationConfigError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from None
    return VisualizationColumns(
        dataset_id=dataset.id,
        dataset_name=dataset.name,
        row_count=int(len(frame)),
        column_count=int(len(frame.columns)),
        columns=columns,
    )


@router.post("/generate", response_model=VisualizationResult)
def generate_visualization(
    payload: VisualizationRequest,
    user: CurrentUser,
    db: DbSession,
) -> VisualizationResult:
    _, frame = load_dataset_frame(db, user.id, payload.dataset_id)
    try:
        result = build_visualization(frame, payload.model_dump())
    except VisualizationConfigError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error)) from None
    return VisualizationResult.model_validate(result)
