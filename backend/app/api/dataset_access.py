"""Shared helpers for accessing a user's stored dataset files.

Visualization and dataset endpoints must use the same ownership check and the
same storage mechanism. These helpers keep server-side paths internal to the
API layer and never expose them in responses.
"""

import uuid
from pathlib import Path

import pandas as pd
from fastapi import HTTPException, status
from sqlalchemy import select

from app.core.config import settings
from app.models import Dataset


def get_owned_dataset(db, user_id: uuid.UUID, dataset_id: uuid.UUID) -> Dataset:
    """Return a dataset only when it belongs to the authenticated user."""
    dataset = db.scalar(select(Dataset).where(Dataset.id == dataset_id, Dataset.user_id == user_id))
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    return dataset


def dataset_path(dataset: Dataset) -> Path:
    """Resolve the server-internal path for a dataset's stored original CSV."""
    return settings.upload_dir / dataset.storage_key


def load_dataset_frame(db, user_id: uuid.UUID, dataset_id: uuid.UUID) -> tuple[Dataset, pd.DataFrame]:
    """Load an owned dataset's original CSV into a read-only DataFrame."""
    dataset = get_owned_dataset(db, user_id, dataset_id)
    path = dataset_path(dataset)
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset file is unavailable")
    try:
        frame = pd.read_csv(path)
    except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError, ValueError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The stored dataset could not be read as a UTF-8 CSV",
        ) from None
    except OSError:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The stored dataset could not be read",
        ) from None
    return dataset, frame
