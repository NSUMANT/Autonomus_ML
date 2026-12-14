import os
import tempfile
import uuid
from pathlib import Path
from typing import Annotated

import pandas as pd
from fastapi import APIRouter, File, HTTPException, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.api.dataset_access import dataset_path, get_owned_dataset
from app.api.dependencies import CurrentUser, DbSession
from app.core.config import settings
from app.models import Dataset, PreprocessingJob
from app.schemas import DatasetList, DatasetRead

router = APIRouter(prefix="/datasets", tags=["datasets"])


def _safe_filename(filename: str | None) -> str:
    cleaned = (filename or "").replace("\\", "/").split("/")[-1].strip()
    if not cleaned or not cleaned.lower().endswith(".csv"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only CSV files are supported")
    return cleaned[:255]


@router.post("/upload", response_model=DatasetRead, status_code=status.HTTP_201_CREATED)
async def upload_dataset(
    user: CurrentUser,
    db: DbSession,
    file: Annotated[UploadFile, File(...)],
) -> Dataset:
    original_filename = _safe_filename(file.filename)
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    dataset_id = uuid.uuid4()
    storage_key = f"{user.id}/{dataset_id}.csv"
    target_path = settings.upload_dir / storage_key
    target_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: Path | None = None
    size = 0

    try:
        with tempfile.NamedTemporaryFile(dir=target_path.parent, prefix=".upload-", delete=False) as temporary:
            temporary_path = Path(temporary.name)
            while chunk := await file.read(64 * 1024):
                size += len(chunk)
                if size > settings.max_upload_size_bytes:
                    limit_mb = settings.max_upload_size_bytes // (1024 * 1024)
                    raise HTTPException(status_code=413, detail=f"CSV exceeds the {limit_mb} MB upload limit")
                temporary.write(chunk)
        if size == 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="CSV file is empty")

        try:
            frame = pd.read_csv(temporary_path)
        except (pd.errors.ParserError, pd.errors.EmptyDataError, UnicodeDecodeError, ValueError):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File is not a valid UTF-8 CSV") from None
        if len(frame.columns) == 0:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="CSV must include at least one column")

        os.replace(temporary_path, target_path)
        temporary_path = None
        columns = [
            {"name": str(column), "data_type": str(dtype)}
            for column, dtype in zip(frame.columns, frame.dtypes, strict=True)
        ]
        dataset = Dataset(
            id=dataset_id,
            user_id=user.id,
            name=original_filename,
            original_filename=original_filename,
            storage_key=storage_key,
            file_size=size,
            row_count=len(frame),
            column_count=len(frame.columns),
            columns=columns,
        )
        db.add(dataset)
        db.commit()
        db.refresh(dataset)
        return dataset
    except HTTPException:
        db.rollback()
        target_path.unlink(missing_ok=True)
        raise
    except (OSError, SQLAlchemyError) as error:
        db.rollback()
        target_path.unlink(missing_ok=True)
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Could not store the dataset") from error
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        await file.close()


@router.get("", response_model=DatasetList)
def list_datasets(user: CurrentUser, db: DbSession) -> DatasetList:
    datasets = list(
        db.scalars(select(Dataset).where(Dataset.user_id == user.id).order_by(Dataset.created_at.desc()))
    )
    return DatasetList(items=datasets, count=len(datasets))


@router.get("/{dataset_id}", response_model=DatasetRead)
def get_dataset(dataset_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Dataset:
    return get_owned_dataset(db, user.id, dataset_id)


@router.get("/{dataset_id}/file", response_class=FileResponse, response_model=None)
def download_dataset_file(dataset_id: uuid.UUID, user: CurrentUser, db: DbSession) -> FileResponse:
    dataset = get_owned_dataset(db, user.id, dataset_id)
    path = dataset_path(dataset)
    if not path.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset file is unavailable")
    return FileResponse(
        path,
        media_type="text/csv",
        filename=dataset.original_filename,
        headers={"Cache-Control": "private, no-store"},
    )


@router.delete("/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dataset(dataset_id: uuid.UUID, user: CurrentUser, db: DbSession) -> Response:
    dataset = get_owned_dataset(db, user.id, dataset_id)
    if db.scalar(select(PreprocessingJob.id).where(PreprocessingJob.dataset_id == dataset.id).limit(1)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Dataset cannot be deleted while preprocessing jobs reference it",
        )
    file_path = dataset_path(dataset)
    try:
        db.delete(dataset)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Dataset cannot be deleted while related records reference it",
        ) from None
    except SQLAlchemyError as error:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not delete the dataset",
        ) from error
    file_path.unlink(missing_ok=True)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
