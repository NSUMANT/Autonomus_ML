"""Add target column and source version to training jobs.

Revision ID: 0011_training_job_target_and_version
Revises: 0010_fix_index_drift
Create Date: 2026-12-13
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0011_training_job_target_and_version"
down_revision: Union[str, None] = "0010_fix_index_drift"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _columns() -> set[str]:
    return {
        column["name"]
        for column in sa.inspect(op.get_bind()).get_columns("training_jobs")
    }


def _indexes() -> set[str]:
    return {
        index["name"]
        for index in sa.inspect(op.get_bind()).get_indexes("training_jobs")
    }


def upgrade() -> None:
    columns = _columns()
    if "target_column" not in columns:
        op.add_column(
            "training_jobs",
            sa.Column("target_column", sa.String(length=255), nullable=True),
        )
    if "source_version_id" not in columns:
        op.add_column(
            "training_jobs",
            sa.Column("source_version_id", sa.Uuid(as_uuid=True), nullable=True),
        )
        op.create_foreign_key(
            "fk_training_jobs_source_version_id",
            "training_jobs",
            "preprocessed_datasets",
            ["source_version_id"],
            ["id"],
            ondelete="SET NULL",
        )
    if "ix_training_jobs_source_version_id" not in _indexes():
        op.create_index(
            "ix_training_jobs_source_version_id",
            "training_jobs",
            ["source_version_id"],
            unique=False,
        )


def downgrade() -> None:
    indexes = _indexes()
    if "ix_training_jobs_source_version_id" in indexes:
        op.drop_index("ix_training_jobs_source_version_id", table_name="training_jobs")

    columns = _columns()
    if "source_version_id" in columns:
        op.drop_constraint(
            "fk_training_jobs_source_version_id",
            "training_jobs",
            type_="foreignkey",
        )
        op.drop_column("training_jobs", "source_version_id")
    if "target_column" in columns:
        op.drop_column("training_jobs", "target_column")
