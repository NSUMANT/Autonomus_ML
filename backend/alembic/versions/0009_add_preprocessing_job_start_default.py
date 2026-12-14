"""Restore the start_time server default for preprocessing jobs.

Revision ID: 0009_add_preprocessing_job_start_default
Revises: 0008_fix_preprocessing_job_source_version
Create Date: 2026-12-13

The ORM omits start_time on insert and relies on the database default. Some
databases created from an earlier schema have no default, so job creation fails
with a NOT NULL violation. Fresh databases already have the default; this
migration only changes databases that need it.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0009_add_preprocessing_job_start_default"
down_revision: Union[str, None] = "0008_fix_preprocessing_job_source_version"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    columns = {
        column["name"]: column
        for column in sa.inspect(op.get_bind()).get_columns("preprocessing_jobs")
    }
    if columns["start_time"]["default"] is None:
        op.alter_column(
            "preprocessing_jobs",
            "start_time",
            existing_type=sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        )


def downgrade() -> None:
    op.alter_column(
        "preprocessing_jobs",
        "start_time",
        existing_type=sa.DateTime(timezone=True),
        server_default=None,
        nullable=False,
    )
