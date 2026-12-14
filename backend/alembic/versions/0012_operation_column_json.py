"""Store preprocessing operation columns as JSON.

Operations such as one-hot encoding can target several columns at once, so the
single ``column`` string column is widened to JSON (a string or a list of
strings).

Revision ID: 0012_operation_column_json
Revises: 0011_training_job_target_and_version
Create Date: 2026-12-14
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0012_operation_column_json"
down_revision: Union[str, None] = "0011_training_job_target_and_version"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _column_type() -> sa.types.TypeEngine:
    bind = op.get_bind()
    column = next(
        column
        for column in sa.inspect(bind).get_columns("preprocessing_operations")
        if column["name"] == "column"
    )
    return column["type"]


def upgrade() -> None:
    bind = op.get_bind()
    if isinstance(_column_type(), sa.JSON):
        return
    if bind.dialect.name == "postgresql":
        # Existing values are plain strings; to_json keeps them valid JSON
        # strings instead of failing the type change.
        op.execute(
            'ALTER TABLE preprocessing_operations '
            'ALTER COLUMN "column" TYPE JSON USING to_json("column")'
        )
    else:
        # SQLite stores JSON as TEXT, so no physical change is required.
        pass


def downgrade() -> None:
    bind = op.get_bind()
    if not isinstance(_column_type(), sa.JSON):
        return
    if bind.dialect.name == "postgresql":
        op.execute(
            'ALTER TABLE preprocessing_operations '
            'ALTER COLUMN "column" TYPE VARCHAR(255) USING "column" #>> \'{}\''
        )
