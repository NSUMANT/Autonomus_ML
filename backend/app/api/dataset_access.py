"""Shared helpers for accessing a user's stored dataset files.

Visualization and dataset endpoints must use the same ownership check and the
same storage mechanism. These helpers keep server-side paths internal to the
API layer and never expose them in responses.
"""

import re
import uuid
from pathlib import Path

import pandas as pd
from fastapi import HTTPException, status
from sqlalchemy import select

from app.core.config import settings
from app.models import Dataset


def version_number_for_name(name: str) -> int | None:
    match = re.search(r"_v(\d+)(?:\.csv)?$", name)
    return int(match.group(1)) if match else None


def get_owned_dataset(db, user_id: uuid.UUID, dataset_id: uuid.UUID) -> Dataset:
    """Return a dataset only when it belongs to the authenticated user."""
    dataset = db.scalar(select(Dataset).where(Dataset.id == dataset_id, Dataset.user_id == user_id))
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    return dataset


def get_owned_preprocessed_dataset(db, user_id: uuid.UUID, dataset_id: uuid.UUID):
    from app.models import PreprocessedDataset
    dataset = db.scalar(
        select(PreprocessedDataset).where(
            PreprocessedDataset.id == dataset_id,
            PreprocessedDataset.user_id == user_id,
        )
    )
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Processed dataset not found")
    return dataset


def get_owned_version_for_dataset(db, user_id: uuid.UUID, dataset_id: uuid.UUID, version_id: uuid.UUID):
    """Return a processed version only when it belongs to the user and source dataset."""
    from app.models import PreprocessedDataset

    version = db.scalar(
        select(PreprocessedDataset).where(
            PreprocessedDataset.id == version_id,
            PreprocessedDataset.user_id == user_id,
            PreprocessedDataset.source_dataset_id == dataset_id,
        )
    )
    if version is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The selected dataset version was not found for this dataset",
        )
    return version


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


def read_frame(path: Path) -> pd.DataFrame:
    """Read a persisted CSV into memory without mutating the stored file."""
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="The stored dataset file is unavailable")
    try:
        return pd.read_csv(path)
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


def load_visualization_frame(
    db,
    user_id: uuid.UUID,
    dataset_id: uuid.UUID,
    version_id: uuid.UUID | None = None,
) -> tuple[Dataset, object | None, pd.DataFrame, bool]:
    """Load the exact frame requested for visualization.

    ``version_id`` always selects a specific saved processed version. When it is
    omitted the original uploaded dataset is loaded. There is deliberately no
    fallback: a missing or foreign version raises instead of silently charting
    the original data.
    """
    dataset = get_owned_dataset(db, user_id, dataset_id)
    if version_id is None:
        _, frame = load_dataset_frame(db, user_id, dataset_id)
        return dataset, None, frame, False

    version = get_owned_version_for_dataset(db, user_id, dataset_id, version_id)
    frame = read_frame(settings.upload_dir / version.storage_key)
    is_active = dataset.active_preprocessed_version_id == version.id
    return dataset, version, frame, is_active
