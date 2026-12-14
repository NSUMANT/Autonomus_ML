"""Add preprocessing_jobs table.

Revision ID: 0004_add_preprocessing_jobs
Revises: 0003_preprocessed_storage_key
Create Date: 2026-12-05
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004_add_preprocessing_jobs"
down_revision: Union[str, None] = "0003_preprocessed_storage_key"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "preprocessing_jobs",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("dataset_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_version_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("mode", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("progress_percentage", sa.Integer(), nullable=False, default=0),
        sa.Column("current_operation", sa.String(), nullable=True),
        sa.Column("completed_operations", sa.JSON(), nullable=False, default=dict),
        sa.Column("pending_operations", sa.JSON(), nullable=False, default=dict),
        sa.Column(
            "start_time",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("end_time", sa.DateTime(timezone=True), nullable=True),
        sa.Column("elapsed_time", sa.Float(), nullable=True),
        sa.Column("execution_logs", sa.JSON(), nullable=False, default=dict),
        sa.Column("error_details", sa.String(length=1000), nullable=True),
        sa.Column("cancellation_state", sa.String(), nullable=False, default="active"),
        sa.Column("resulting_dataset_version_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.ForeignKeyConstraint(["dataset_id"], ["datasets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["source_version_id"], ["preprocessed_datasets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["resulting_dataset_version_id"], ["preprocessed_datasets.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_preprocessing_jobs_user_id", "preprocessing_jobs", ["user_id"], unique=False)
    op.create_index("ix_preprocessing_jobs_dataset_id", "preprocessing_jobs", ["dataset_id"], unique=False)
    op.create_index("ix_preprocessing_jobs_source_version_id", "preprocessing_jobs", ["source_version_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_preprocessing_jobs_source_version_id", table_name="preprocessing_jobs")
    op.drop_index("ix_preprocessing_jobs_dataset_id", table_name="preprocessing_jobs")
    op.drop_index("ix_preprocessing_jobs_user_id", table_name="preprocessing_jobs")
    op.drop_table("preprocessing_jobs")