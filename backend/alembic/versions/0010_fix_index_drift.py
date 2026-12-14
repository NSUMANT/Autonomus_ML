"""Reconcile legacy indexes with the current ORM models.

Revision ID: 0010_fix_index_drift
Revises: 0009_add_preprocessing_job_start_default
Create Date: 2026-12-13

Some databases were created before index definitions were finalised. This
migration only adds/drops the indexes that Alembic autogenerate reports as
drift, and inspects the live schema first so it is safe on fresh databases.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0010_fix_index_drift"
down_revision: Union[str, None] = "0009_add_preprocessing_job_start_default"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _index_names(table: str) -> set[str]:
    return {index["name"] for index in sa.inspect(op.get_bind()).get_indexes(table)}


def upgrade() -> None:
    operations_indexes = _index_names("preprocessing_operations")
    if "ix_preprocessing_operations_user_id" not in operations_indexes:
        op.create_index(
            "ix_preprocessing_operations_user_id",
            "preprocessing_operations",
            ["user_id"],
            unique=False,
        )
    if "ix_preprocessing_operations_source_dataset_id" not in operations_indexes:
        op.create_index(
            "ix_preprocessing_operations_source_dataset_id",
            "preprocessing_operations",
            ["source_dataset_id"],
            unique=False,
        )

    # The ORM declares email uniqueness as a constraint, not a second index;
    # the unique constraint remains in place.
    if "ix_users_email" in _index_names("users"):
        op.drop_index("ix_users_email", table_name="users")

    # Status is not indexed by the ORM; drop the legacy redundant index.
    if "ix_preprocessing_jobs_status" in _index_names("preprocessing_jobs"):
        op.drop_index("ix_preprocessing_jobs_status", table_name="preprocessing_jobs")


def downgrade() -> None:
    if "ix_preprocessing_jobs_status" not in _index_names("preprocessing_jobs"):
        op.create_index(
            "ix_preprocessing_jobs_status",
            "preprocessing_jobs",
            ["status"],
            unique=False,
        )

    if "ix_users_email" not in _index_names("users"):
        op.create_index("ix_users_email", "users", ["email"], unique=True)

    operations_indexes = _index_names("preprocessing_operations")
    if "ix_preprocessing_operations_source_dataset_id" in operations_indexes:
        op.drop_index(
            "ix_preprocessing_operations_source_dataset_id",
            table_name="preprocessing_operations",
        )
    if "ix_preprocessing_operations_user_id" in operations_indexes:
        op.drop_index(
            "ix_preprocessing_operations_user_id",
            table_name="preprocessing_operations",
        )
