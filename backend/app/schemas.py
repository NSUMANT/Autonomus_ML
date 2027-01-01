from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from datetime import datetime
from typing import Any, Literal, Optional
from uuid import UUID

OperationType = Literal[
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
]


class ColumnProfile(BaseModel):
    """Schema for a single column profile from dataset profiling."""
    model_config = ConfigDict(from_attributes=True)
    name: str
    dtype: str
    semantic_type: Literal["numerical", "categorical", "boolean", "datetime", "other"]
    missing_count: int
    missing_percentage: float
    unique_count: int
    unique_percentage: float
    constant: bool
    all_missing: bool
    identifier_candidate: bool
    target_candidate: bool
    sample_values: list[str]
    infinite_count: int
    numeric_stats: Optional[dict[str, Any]] = None
    categorical_stats: Optional[dict[str, Any]] = None
    datetime_stats: Optional[dict[str, Any]] = None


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
    columns: list[dict[str, Any]]
    active_preprocessed_version_id: UUID | None = None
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
    version_id: UUID | None = None
    version_number: int | None = None
    is_active_version: bool = False


class VisualizationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_id: UUID
    version_id: UUID | None = None
    chart_type: Literal["bar", "pie", "histogram", "scatter", "line", "box", "heatmap"]
    x_column: str | None = Field(default=None, max_length=255)
    y_column: str | None = Field(default=None, max_length=255)
    group_column: str | None = Field(default=None, max_length=255)
    color_column: str | None = Field(default=None, max_length=255)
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

# Preprocessing schemas

class DatasetColumn(BaseModel):
    """A column definition for a dataset."""
    model_config = ConfigDict(from_attributes=True)
    name: str
    data_type: str
    missing_count: int | None = None
    unique_count: int | None = None


class QualityIssues(BaseModel):
    """A quality issue identified during profiling."""
    model_config = ConfigDict(from_attributes=True)
    severity: Literal["info", "warning", "critical"]
    code: str
    message: str
    columns: list[str] = Field(default_factory=list)


class TargetSuggestion(BaseModel):
    """A suggested target column from profiling."""
    model_config = ConfigDict(from_attributes=True)
    column: str
    confidence: float
    reason: str


# Preprocessing schemas

class MissingValueStrategy(BaseModel):
    """Request to apply missing value strategies per column."""
    model_config = ConfigDict(extra="forbid")
    dataset_id: UUID
    strategies: dict[str, str]  # column -> strategy name

    @field_validator("strategies")
    @classmethod
    def strategies_must_not_be_empty(cls, v: dict[str, str]) -> dict[str, str]:
        if not v:
            raise ValueError("At least one column-strategy mapping must be provided")
        return v


class MissingValueAnalysis(BaseModel):
    """Per-column missing value analysis."""
    model_config = ConfigDict(from_attributes=True)
    row_count: int
    column_count: int
    columns_with_missing: int
    total_missing_cells: int
    columns: list[dict[str, Any]]


class DuplicateAnalysis(BaseModel):
    """Schema for duplicate row analysis."""
    model_config = ConfigDict(from_attributes=True)
    row_count: int
    duplicate_rows: int
    unique_rows: int
    duplicate_percentage: float
    duplicate_groups: int
    columns: list[str]
    keep: str
    preview: list[dict[str, Any]]
    truncated: bool


class OutlierAnalysisRequest(BaseModel):
    """Request for outlier analysis."""
    model_config = ConfigDict(extra="forbid")
    dataset_id: UUID
    columns: list[str]
    method: Literal["iqr", "zscore"] = "iqr"
    threshold: float = Field(default=None, ge=0.1, le=10.0)
    handling: Literal["none", "remove_rows", "cap", "median"] = "none"


class OutlierAnalysisResult(BaseModel):
    """Response for outlier analysis."""
    model_config = ConfigDict(from_attributes=True)
    dataset_id: UUID
    row_count_before: int
    row_count_after: int
    rows_removed: int
    handling: str
    columns: list[str]
    results: list[dict[str, Any]]


class EncodingRequest(BaseModel):
    """Request for categorical encoding."""
    model_config = ConfigDict(extra="forbid")
    dataset_id: UUID
    columns: list[str]
    encoding_type: Literal["label", "onehot", "ordinal"] = "label"
    orders: dict[str, list[str]] | None = None
    drop_first: bool = False
    allow_high_cardinality: bool = False


class EncodingResult(BaseModel):
    """Response for encoding."""
    model_config = ConfigDict(from_attributes=True)
    dataset_id: UUID
    encoding_type: str
    columns_encoded: int
    new_columns: list[str] = Field(default_factory=list)
    reports: list[dict[str, Any]]


class ScalerConfig(BaseModel):
    """Configuration for feature scaling."""
    model_config = ConfigDict(from_attributes=True)
    scaler_type: Literal["standard", "minmax", "robust", "maxabs", "normalize"]
    feature_range: tuple[float, float] = Field(default=(0.0, 1.0), ge=0.0)

    @field_validator("feature_range")
    @classmethod
    def feature_range_must_be_ascending(cls, v: tuple[float, float]) -> tuple[float, float]:
        if v[0] >= v[1]:
            raise ValueError("feature_range must be (min, max) with min < max")
        return v


class ScalingRequest(BaseModel):
    """Request for feature scaling."""
    model_config = ConfigDict(extra="forbid")
    dataset_id: UUID
    columns: list[str]
    scaler_type: Literal["standard", "minmax", "robust", "maxabs", "normalize"] = "standard"
    feature_range: tuple[float, float] | None = None


class ScalerState(BaseModel):
    """Fitted scaler state for reproducibility."""
    model_config = ConfigDict(from_attributes=True)
    column: str
    scaler_type: str
    mean: float | None = None
    scale: float | None = None
    min_val: float | None = None
    max_val: float | None = None
    data_range: float | None = None


class ScalingResult(BaseModel):
    """Response for feature scaling."""
    model_config = ConfigDict(from_attributes=True)
    dataset_id: UUID
    scaler_type: str
    columns_scaled: int
    fitted_parameters: list[ScalerState]
    row_count_before: int
    row_count_after: int


class TypeConversionRequest(BaseModel):
    """Request for type conversion."""
    model_config = ConfigDict(extra="forbid")
    dataset_id: UUID
    column: str
    target_type: Literal["integer", "float", "boolean", "string", "category", "datetime"]


class TypeConversionResult(BaseModel):
    """Response for type conversion."""
    model_config = ConfigDict(from_attributes=True)
    dataset_id: UUID
    column: str
    target_type: str
    original_dtype: str
    final_dtype: str
    errors: list[str] = Field(default_factory=list)
    invalid_count: int


class FeatureCleaningRequest(BaseModel):
    """Request for feature cleaning."""
    model_config = ConfigDict(extra="forbid")
    dataset_id: UUID
    operation: Literal[
        "drop_column",
        "remove_constant",
        "remove_duplicate_columns",
        "rename",
        "trim_whitespace",
        "normalize_categorical",
    ]
    column: str
    parameters: dict[str, Any] = Field(default_factory=dict)


class FeatureCleaningResult(BaseModel):
    """Response for feature cleaning."""
    model_config = ConfigDict(from_attributes=True)
    dataset_id: UUID
    operation: str
    column: str
    report: dict[str, Any]


class PipelineStep(BaseModel):
    """A single step in a preprocessing pipeline."""
    model_config = ConfigDict(from_attributes=True)
    step_id: str
    operation: OperationType
    column: str | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True


class PipelineConfig(BaseModel):
    """Configuration for a preprocessing pipeline."""
    model_config = ConfigDict(from_attributes=True)
    pipeline_id: str
    name: str
    description: str | None = None
    target_column: str | None = None
    step_count: int
    steps: list[PipelineStep]


class ProfileResponse(BaseModel):
    """Response for dataset profiling."""
    model_config = ConfigDict(from_attributes=True)
    dataset_id: UUID
    dataset_name: str
    row_count: int
    column_count: int
    missing_cells: int
    missing_percentage: float
    complete_rows: int
    complete_percentage: float
    duplicate_rows: int
    duplicate_percentage: float
    # Deprecated: the composite quality score was removed from the product.
    # The field stays optional for backward compatibility with older clients.
    quality_score: int | None = None
    numeric_column_count: int
    categorical_column_count: int
    constant_columns: list[str]
    identifier_columns: list[str]
    target_suggestions: list[dict[str, Any]]
    quality_issues: list[dict[str, Any]]
    columns: list[ColumnProfile]
    preview: dict[str, Any]


class PreprocessingStepInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    step_id: str | None = None
    operation: str = Field(min_length=1, max_length=100)
    column: str | list[str] | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = True


class SavePreprocessedVersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: UUID
    name: str | None = Field(default=None, max_length=255)
    steps: list[PreprocessingStepInput] = Field(min_length=1, max_length=100)
    notes: str | None = Field(default=None, max_length=1000)


class PreprocessedDatasetRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    source_dataset_id: UUID
    name: str
    file_size: int
    row_count: int
    column_count: int
    columns: list[dict[str, str]]
    preprocessing_config: dict[str, Any]
    created_at: datetime
    version_number: int | None = None
    is_active: bool = False
    is_latest: bool = False


class PreprocessedDatasetList(BaseModel):
    items: list[PreprocessedDatasetRead]
    count: int
    active_version_id: UUID | None = None


class RollbackVersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    target_version_id: UUID | None = None
    notes: str | None = Field(default=None, max_length=1000)


class BatchStepResult(BaseModel):
    step_id: str
    operation: str
    column: str | list[str] | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    rows_before: int | None = None
    cols_before: int | None = None
    rows_after: int | None = None
    cols_after: int | None = None
    status: Literal["applied", "failed", "skipped"] = "applied"
    error: str | None = None
    report: dict[str, Any] | None = None


class ApplyBatchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: UUID
    steps: list[PreprocessingStepInput] = Field(min_length=1, max_length=100)
    save_version: bool = True
    name: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=1000)


class ApplyBatchResponse(BaseModel):
    dataset_id: UUID
    operations: list[BatchStepResult]
    rows_before: int
    cols_before: int
    rows_after: int
    cols_after: int
    applied_count: int
    failed_count: int = 0
    cursor_index: int
    working_row_count: int
    working_column_count: int
    version: PreprocessedDatasetRead | None = None

class PreviewPreprocessingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: UUID
    steps: list[PreprocessingStepInput] = Field(default_factory=list, max_length=100)

class PreviewStepResult(BaseModel):
    step_id: str | None = None
    operation: str
    column: str | list[str] | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    status: Literal["applied", "failed"] = "applied"
    report: dict[str, Any] = Field(default_factory=dict)

class PreviewPreprocessingResponse(BaseModel):
    dataset_id: UUID
    row_count_before: int
    row_count_after: int
    column_count_before: int
    column_count_after: int
    columns: list[dict[str, str]]
    steps: list[PreviewStepResult]
    preview_rows: list[dict[str, Any]] = Field(default_factory=list)

class RestoreVersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version_id: UUID
    name: str | None = Field(default=None, max_length=255)
    notes: str | None = Field(default=None, max_length=1000)

class PreprocessingSessionState(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: UUID
    active_steps: list[PreprocessingStepInput] = Field(default_factory=list, max_length=200)
    undone_steps: list[PreprocessingStepInput] = Field(default_factory=list, max_length=200)
    history: list[dict[str, Any]] = Field(default_factory=list, max_length=500)

class PreprocessingOperationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    session_id: UUID
    source_dataset_id: UUID
    step_id: str
    operation: str
    column: str | list[str] | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    order_index: int
    status: str  # applied | undone | reapplied
    rows_before: int | None = None
    cols_before: int | None = None
    rows_after: int | None = None
    cols_after: int | None = None
    report: dict[str, Any] | None = None
    executed_at: datetime
    undone_at: datetime | None = None
    reapplied_at: datetime | None = None


class ApplyOperationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: UUID
    step_id: str = Field(min_length=1, max_length=255)
    operation: str = Field(min_length=1, max_length=100)
    column: str | list[str] | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)


class ApplyOperationResponse(BaseModel):
    operation_id: UUID
    step_id: str
    operation: str
    column: str | list[str] | None = None
    status: str  # applied
    order_index: int
    rows_before: int | None = None
    cols_before: int | None = None
    rows_after: int | None = None
    cols_after: int | None = None
    report: dict[str, Any] | None = None
    cursor_index: int
    working_row_count: int
    working_column_count: int


class UndoRedoResponse(BaseModel):
    step_id: str
    operation: str
    column: str | list[str] | None = None
    status: str  # undone | reapplied
    order_index: int
    cursor_index: int
    working_row_count: int
    working_column_count: int


class SessionPreviewResponse(BaseModel):
    dataset_id: UUID
    working_row_count: int
    working_column_count: int
    cursor_index: int
    applied_count: int
    columns: list[dict[str, str]]
    preview_rows: list[dict[str, Any]] = Field(default_factory=list)


class PreprocessingSessionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    source_dataset_id: UUID
    active_steps: list[dict[str, Any]]
    undone_steps: list[dict[str, Any]]
    history: list[dict[str, Any]]
    current_cursor_index: int
    operations: list[PreprocessingOperationRead] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


# Preprocessing job lifecycle schemas

class PreprocessingJobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: UUID
    mode: Literal["automatic", "manual"] = "manual"


class PreprocessingJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    dataset_id: UUID
    source_version_id: UUID | None = None
    mode: str
    status: str  # queued | running | completed | failed | cancelled
    progress_percentage: int
    current_operation: str | None = None
    completed_operations: dict[str, Any] = Field(default_factory=dict)
    pending_operations: dict[str, Any] = Field(default_factory=dict)
    start_time: datetime
    end_time: datetime | None = None
    elapsed_time: float | None = None
    execution_logs: dict[str, Any] = Field(default_factory=dict)
    error_details: str | None = None
    cancellation_state: str  # active | cancelled | paused
    resulting_dataset_version_id: UUID | None = None


class PreprocessingJobList(BaseModel):
    items: list[PreprocessingJobRead]
    count: int


# Training and saved-model schemas

class TrainingJobCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_id: UUID
    version_id: UUID | None = None
    target_column: str = Field(min_length=1, max_length=255)
    problem_type: Literal["classification", "regression"]
    preprocessing_enabled: bool = False
    preprocessing_config: dict[str, Any] = Field(default_factory=dict)
    algorithms: list[str] = Field(min_length=1)
    test_size: float = Field(default=0.2, ge=0.1, le=0.5)
    random_state: int = Field(default=42, ge=0)


class RetrainingRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    algorithms: list[str] = Field(min_length=1)
    dataset_id: UUID | None = None
    preprocessing_mode: Literal["reuse_saved", "configure"] | None = None
    test_size: float | None = Field(default=None, ge=0.1, le=0.5)
    random_state: int | None = Field(default=None, ge=0)
    preprocessing_enabled: bool | None = None
    preprocessing_config: dict[str, Any] | None = None


class RetrainingCompatibilityRead(BaseModel):
    model_id: UUID
    source_version_id: UUID
    algorithm: str
    problem_type: str
    target_column: str
    dataset_id: UUID
    dataset_version_id: UUID | None = None
    dataset_name: str
    row_count: int
    column_count: int
    status: Literal["compatible", "compatible_with_changes", "incompatible"]
    required_features: list[str] = Field(default_factory=list)
    missing_features: list[str] = Field(default_factory=list)
    additional_features: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    preprocessing_config: dict[str, Any] = Field(default_factory=dict)
    preprocessing_enabled: bool = False


class TrainingExperimentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_id: UUID
    algorithm: str
    parameters: dict[str, Any] = Field(default_factory=dict)
    metrics: dict[str, Any] = Field(default_factory=dict)
    status: str
    error_message: str | None = None
    model_artifact_path: str | None = None
    preprocessing_artifact_path: str | None = None
    mlflow_run_id: str | None = None
    mlflow_experiment_id: str | None = None
    execution_seconds: float | None = None
    created_at: datetime
    completed_at: datetime | None = None


class TrainingJobRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    job_type: str = "initial"
    source_model_id: UUID | None = None
    dataset_id: UUID
    source_version_id: UUID | None = None
    target_column: str | None = None
    problem_type: str
    preprocessing_enabled: bool
    preprocessing_config: dict[str, Any] = Field(default_factory=dict)
    algorithms: list[str] = Field(default_factory=list)
    status: str
    error_message: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    progress_percentage: int = 0
    current_algorithm: str | None = None
    execution_logs: list[dict[str, Any]] = Field(default_factory=list)
    elapsed_seconds: float | None = None
    experiments: list[TrainingExperimentRead] = Field(default_factory=list)


class TrainingJobList(BaseModel):
    items: list[TrainingJobRead]
    count: int


class SaveModelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    experiment_id: UUID
    name: str | None = Field(default=None, max_length=255)
    model_id: UUID | None = None


class ModelVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    model_id: UUID
    version_number: int
    experiment_id: UUID
    algorithm: str
    metrics: dict[str, Any] = Field(default_factory=dict)
    model_artifact_path: str
    preprocessing_artifact_path: str | None = None
    training_parameters: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class ModelRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    problem_type: str
    source_dataset_id: UUID
    created_at: datetime
    versions: list[ModelVersionRead] = Field(default_factory=list)


class ModelList(BaseModel):
    items: list[ModelRead]
    count: int
