import enum
import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Enum, ForeignKey, JSON, String, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

problem_type_enum = Enum("classification", "regression", name="problem_type_enum")
job_status_enum = Enum("pending", "running", "completed", "failed", name="job_status_enum")


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(80), nullable=False)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(512), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    datasets: Mapped[list["Dataset"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    training_jobs: Mapped[list["TrainingJob"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    preprocessing_jobs: Mapped[list["PreprocessingJob"]] = relationship(back_populates="owner", cascade="all, delete-orphan")
    models: Mapped[list["Model"]] = relationship(back_populates="owner", cascade="all, delete-orphan")


class Dataset(Base):
    __tablename__ = "datasets"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    file_size: Mapped[int] = mapped_column(nullable=False)
    row_count: Mapped[int] = mapped_column(nullable=False)
    column_count: Mapped[int] = mapped_column(nullable=False)
    columns: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    active_preprocessed_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "preprocessed_datasets.id",
            ondelete="SET NULL",
            name="fk_datasets_active_preprocessed_version_id",
            use_alter=True,
        ),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    owner: Mapped[User] = relationship(back_populates="datasets")
    preprocessed_versions: Mapped[list["PreprocessedDataset"]] = relationship(
        back_populates="source_dataset",
        cascade="all, delete-orphan",
        foreign_keys="PreprocessedDataset.source_dataset_id",
    )
    active_preprocessed_version: Mapped["PreprocessedDataset | None"] = relationship(
        foreign_keys=[active_preprocessed_version_id],
        post_update=True,
    )


class ProblemType(str, enum.Enum):
    classification = "classification"
    regression = "regression"


class JobStatus(str, enum.Enum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"


class TrainingJob(Base):
    __tablename__ = "training_jobs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("datasets.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    source_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("preprocessed_datasets.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    target_column: Mapped[str | None] = mapped_column(String(255), nullable=True)
    problem_type: Mapped[ProblemType] = mapped_column(problem_type_enum, nullable=False)
    preprocessing_enabled: Mapped[bool] = mapped_column(nullable=False, default=False)
    preprocessing_config: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    algorithms: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[JobStatus] = mapped_column(job_status_enum, nullable=False, default=JobStatus.pending)
    error_message: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    owner: Mapped[User] = relationship(back_populates="training_jobs")
    dataset: Mapped[Dataset] = relationship(foreign_keys=[dataset_id])
    source_version: Mapped["PreprocessedDataset | None"] = relationship(foreign_keys=[source_version_id])
    experiments: Mapped[list["Experiment"]] = relationship(back_populates="job", cascade="all, delete-orphan")


class Experiment(Base):
    __tablename__ = "experiments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    job_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("training_jobs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    algorithm: Mapped[str] = mapped_column(String(100), nullable=False)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    status: Mapped[JobStatus] = mapped_column(job_status_enum, nullable=False, default=JobStatus.pending)
    error_message: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    model_artifact_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    preprocessing_artifact_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    job: Mapped[TrainingJob] = relationship(back_populates="experiments")


class PreprocessedDataset(Base):
    __tablename__ = "preprocessed_datasets"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    file_size: Mapped[int] = mapped_column(nullable=False)
    row_count: Mapped[int] = mapped_column(nullable=False)
    column_count: Mapped[int] = mapped_column(nullable=False)
    columns: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    preprocessing_config: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    owner: Mapped[User] = relationship()
    source_dataset: Mapped[Dataset] = relationship(
        back_populates="preprocessed_versions",
        foreign_keys=[source_dataset_id],
    )
    preprocessing_job: Mapped["PreprocessingJob | None"] = relationship(
        back_populates="result_version",
        foreign_keys="PreprocessingJob.resulting_dataset_version_id",
    )


class Model(Base):
    __tablename__ = "models"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    problem_type: Mapped[ProblemType] = mapped_column(problem_type_enum, nullable=False)
    source_dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("datasets.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    owner: Mapped[User] = relationship(back_populates="models")
    source_dataset: Mapped[Dataset] = relationship()
    versions: Mapped[list["ModelVersion"]] = relationship(back_populates="model", cascade="all, delete-orphan", order_by="ModelVersion.version_number.desc()")


class ModelVersion(Base):
    __tablename__ = "model_versions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    model_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("models.id", ondelete="CASCADE"), nullable=False, index=True
    )
    version_number: Mapped[int] = mapped_column(nullable=False)
    experiment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("experiments.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    algorithm: Mapped[str] = mapped_column(String(100), nullable=False)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    model_artifact_path: Mapped[str] = mapped_column(String(500), nullable=False)
    preprocessing_artifact_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    training_parameters: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    model: Mapped[Model] = relationship(back_populates="versions")
    experiment: Mapped[Experiment] = relationship()

class PreprocessingSession(Base):
    __tablename__ = "preprocessing_sessions"
    __table_args__ = (UniqueConstraint("user_id", "source_dataset_id", name="uq_preprocessing_sessions_user_dataset"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    source_dataset_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    active_steps: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    undone_steps: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    history: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    current_cursor_index: Mapped[int] = mapped_column(nullable=False, default=-1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    owner: Mapped[User] = relationship()
    source_dataset: Mapped[Dataset] = relationship()
    operations: Mapped[list["PreprocessingOperation"]] = relationship(
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="PreprocessingOperation.order_index",
    )


class PreprocessingOperation(Base):
    """A single applied/undone/reapplied preprocessing operation in a session.

    This is the normalized audit trail behind undo/redo. The working dataset
    state is deterministic: source dataset + all operations with status
    'applied'/'reapplied' up to current_cursor_index, executed in order.
    Original uploaded datasets and saved processed versions are never touched.
    """

    __tablename__ = "preprocessing_operations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False, index=True
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("preprocessing_sessions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    operation: Mapped[str] = mapped_column(String(100), nullable=False)
    # JSON so a single operation can target several columns (for example
    # one-hot encoding several categorical features at once).
    column: Mapped[str | list[str] | None] = mapped_column(JSON, nullable=True)
    parameters: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    step_id: Mapped[str] = mapped_column(String(255), nullable=False)
    order_index: Mapped[int] = mapped_column(nullable=False, default=0)
    status: Mapped[str] = mapped_column(nullable=False, default="applied")  # applied | undone | reapplied
    rows_before: Mapped[int | None] = mapped_column(nullable=True)
    cols_before: Mapped[int | None] = mapped_column(nullable=True)
    rows_after: Mapped[int | None] = mapped_column(nullable=True)
    cols_after: Mapped[int | None] = mapped_column(nullable=True)
    report: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reapplied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    owner: Mapped[User] = relationship()
    source_dataset: Mapped[Dataset] = relationship()
    session: Mapped["PreprocessingSession"] = relationship(back_populates="operations")


class PreprocessingJob(Base):
    __tablename__ = "preprocessing_jobs"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("datasets.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    source_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("preprocessed_datasets.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    mode: Mapped[str] = mapped_column(nullable=False)  # "automatic" or "manual"
    status: Mapped[str] = mapped_column(nullable=False)  # "queued", "running", "completed", "failed", "cancelled"
    progress_percentage: Mapped[int] = mapped_column(nullable=False, default=0)
    current_operation: Mapped[str | None] = mapped_column(String, nullable=True)
    completed_operations: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    pending_operations: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    start_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    end_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    elapsed_time: Mapped[float | None] = mapped_column(nullable=True)
    execution_logs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    error_details: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    cancellation_state: Mapped[str] = mapped_column(
        nullable=False, default="active"
    )  # "active", "cancelled", "paused"
    resulting_dataset_version_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("preprocessed_datasets.id", ondelete="SET NULL"),
        nullable=True,
    )

    owner: Mapped[User] = relationship(back_populates="preprocessing_jobs")
    dataset: Mapped[Dataset] = relationship(foreign_keys=[dataset_id])
    result_version: Mapped["PreprocessedDataset | None"] = relationship(
        back_populates="preprocessing_job", cascade="all", foreign_keys=[resulting_dataset_version_id]
    )
