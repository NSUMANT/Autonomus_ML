from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class UserCreate(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    email: EmailStr
    password: str = Field(min_length=8, max_length=256)

    @field_validator("username")
    @classmethod
    def username_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Username cannot be blank")
        return value


class UserLogin(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    username: str
    email: EmailStr
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserPublic


class DatasetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    original_filename: str
    file_size: int
    row_count: int
    column_count: int
    columns: list[dict[str, str]]
    created_at: datetime


class DatasetList(BaseModel):
    items: list[DatasetRead]
    count: int


class VisualizationColumn(BaseModel):
    name: str
    dtype: str
    semantic_type: Literal["numerical", "categorical", "boolean", "datetime", "other"]
    unique_count: int
    missing_count: int
    sample_values: list[str]
    categorical_allowed: bool


class VisualizationColumns(BaseModel):
    dataset_id: UUID
    dataset_name: str
    row_count: int
    column_count: int
    columns: list[VisualizationColumn]
    warnings: list[str] = Field(default_factory=list)


class VisualizationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_id: UUID
    chart_type: Literal["bar", "pie", "histogram", "scatter", "line", "box", "heatmap"]
    x_column: str | None = Field(default=None, max_length=255)
    y_column: str | None = Field(default=None, max_length=255)
    group_column: str | None = Field(default=None, max_length=255)
    columns: list[str] = Field(default_factory=list, max_length=8)
    aggregation: Literal["count", "sum", "mean", "min", "max"] = "count"
    sort: Literal[
        "none",
        "category_asc",
        "category_desc",
        "value_asc",
        "value_desc",
        "x_asc",
        "x_desc",
    ] = "none"
    bins: int = Field(default=10, ge=2, le=100)
    opacity: float = Field(default=0.75, ge=0.1, le=1)
    point_size: int = Field(default=5, ge=2, le=15)
    correlation: Literal["pearson", "spearman"] = "pearson"


class VisualizationResult(BaseModel):
    chart_type: Literal["bar", "pie", "histogram", "scatter", "line", "box", "heatmap"]
    title: str
    data: dict[str, Any]
    summary: dict[str, Any]
