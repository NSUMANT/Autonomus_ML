"""Add training_jobs, experiments, models, model_versions, preprocessed_datasets.

Revision ID: 0002_training_experiments_models
Revises: 0001_initial
Create Date: 2026-11-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_training_experiments_models"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Enum types (create only if they do not already exist)
    op.execute(
        "DO $$ "
        "BEGIN "
        "IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'problem_type_enum') THEN "
        "CREATE TYPE problem_type_enum AS ENUM ('classification', 'regression'); "
        "END IF; "
        "END $$ ;"
    )
    op.execute(
        "DO $$ "
        "BEGIN "
        "IF NOT EXISTS (SELECT 1 FROM pg_type WHERE typname = 'job_status_enum') THEN "
        "CREATE TYPE job_status_enum AS ENUM ('pending', 'running', 'completed', 'failed'); "
        "END IF; "
        "END $$ ;"
    )

    problem_type_enum = sa.Enum(
        "classification", "regression", name="problem_type_enum", create_type=False
    )
    job_status_enum = sa.Enum(
        "pending", "running", "completed", "failed", name="job_status_enum", create_type=False
    )

    # training_jobs table
    op.create_table(
        "training_jobs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("dataset_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("problem_type", problem_type_enum, nullable=False),
        sa.Column("preprocessing_enabled", sa.Boolean(), nullable=False, default=False),
        sa.Column("preprocessing_config", sa.JSON(), nullable=False, default=dict),
        sa.Column("algorithms", sa.JSON(), nullable=False, default=list),
        sa.Column("status", job_status_enum, nullable=False, default="pending"),
        sa.Column("error_message", sa.String(length=1000), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["dataset_id"], ["datasets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_training_jobs_user_id", "training_jobs", ["user_id"], unique=False)
    op.create_index("ix_training_jobs_dataset_id", "training_jobs", ["dataset_id"], unique=False)

    # experiments table
    op.create_table(
        "experiments",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("job_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("algorithm", sa.String(length=100), nullable=False),
        sa.Column("parameters", sa.JSON(), nullable=False, default=dict),
        sa.Column("metrics", sa.JSON(), nullable=False, default=dict),
        sa.Column("status", job_status_enum, nullable=False, default="pending"),
        sa.Column("error_message", sa.String(length=1000), nullable=True),
        sa.Column("model_artifact_path", sa.String(length=500), nullable=True),
        sa.Column("preprocessing_artifact_path", sa.String(length=500), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["job_id"], ["training_jobs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_experiments_job_id", "experiments", ["job_id"], unique=False)

    # preprocessed_datasets table
    op.create_table(
        "preprocessed_datasets",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_dataset_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("storage_key", sa.String(length=80), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("row_count", sa.Integer(), nullable=False),
        sa.Column("column_count", sa.Integer(), nullable=False),
        sa.Column("columns", sa.JSON(), nullable=False),
        sa.Column("preprocessing_config", sa.JSON(), nullable=False, default=dict),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["source_dataset_id"], ["datasets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("storage_key"),
    )
    op.create_index("ix_preprocessed_datasets_user_id", "preprocessed_datasets", ["user_id"], unique=False)
    op.create_index("ix_preprocessed_datasets_source_dataset_id", "preprocessed_datasets", ["source_dataset_id"], unique=False)

    # models table
    op.create_table(
        "models",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("problem_type", problem_type_enum, nullable=False),
        sa.Column("source_dataset_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["source_dataset_id"], ["datasets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_models_user_id", "models", ["user_id"], unique=False)
    op.create_index("ix_models_source_dataset_id", "models", ["source_dataset_id"], unique=False)

    # model_versions table
    op.create_table(
        "model_versions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("model_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("version_number", sa.Integer(), nullable=False),
        sa.Column("experiment_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("algorithm", sa.String(length=100), nullable=False),
        sa.Column("metrics", sa.JSON(), nullable=False, default=dict),
        sa.Column("model_artifact_path", sa.String(length=500), nullable=False),
        sa.Column("preprocessing_artifact_path", sa.String(length=500), nullable=True),
        sa.Column("training_parameters", sa.JSON(), nullable=False, default=dict),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["experiment_id"], ["experiments.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["model_id"], ["models.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_model_versions_model_id", "model_versions", ["model_id"], unique=False)
    op.create_index("ix_model_versions_experiment_id", "model_versions", ["experiment_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_model_versions_experiment_id", table_name="model_versions")
    op.drop_index("ix_model_versions_model_id", table_name="model_versions")
    op.drop_table("model_versions")

    op.drop_index("ix_models_source_dataset_id", table_name="models")
    op.drop_index("ix_models_user_id", table_name="models")
    op.drop_table("models")

    op.drop_index("ix_preprocessed_datasets_source_dataset_id", table_name="preprocessed_datasets")
    op.drop_index("ix_preprocessed_datasets_user_id", table_name="preprocessed_datasets")
    op.drop_table("preprocessed_datasets")

    op.drop_index("ix_experiments_job_id", table_name="experiments")
    op.drop_table("experiments")

    op.drop_index("ix_training_jobs_dataset_id", table_name="training_jobs")
    op.drop_index("ix_training_jobs_user_id", table_name="training_jobs")
    op.drop_table("training_jobs")

    # Drop enum types
    job_status_enum = sa.Enum("pending", "running", "completed", "failed", name="job_status_enum")
    job_status_enum.drop(op.get_bind(), checkfirst=True)

    problem_type_enum = sa.Enum("classification", "regression", name="problem_type_enum")
    problem_type_enum.drop(op.get_bind(), checkfirst=True)