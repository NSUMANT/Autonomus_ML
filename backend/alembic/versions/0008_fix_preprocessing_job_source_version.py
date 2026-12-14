"""Align preprocessing_jobs.source_version_id with the ORM model.

Revision ID: 0008_fix_preprocessing_job_source_version
Revises: 0007_add_active_preprocessed_version
Create Date: 2026-12-13

Some databases created the preprocessing_jobs table from an earlier schema
where source_version_id was NOT NULL and referenced datasets.id. The model and
API treat it as an optional pointer to a saved preprocessed version, so this
migration reconciles existing databases without changing fresh installs.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0008_fix_preprocessing_job_source_version"
down_revision: Union[str, None] = "0007_add_active_preprocessed_version"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLE = "preprocessing_jobs"
COLUMN = "source_version_id"
CONSTRAINT = "preprocessing_jobs_source_version_id_fkey"
INDEX = "ix_preprocessing_jobs_source_version_id"


def _source_version_foreign_keys() -> list[dict]:
    inspector = sa.inspect(op.get_bind())
    return [
        fk
        for fk in inspector.get_foreign_keys(TABLE)
        if fk.get("constrained_columns") == [COLUMN]
    ]


def upgrade() -> None:
    inspector = sa.inspect(op.get_bind())
    columns = {column["name"]: column for column in inspector.get_columns(TABLE)}
    source_version = columns.get(COLUMN)
    if source_version is None:
        return

    for foreign_key in _source_version_foreign_keys():
        op.drop_constraint(foreign_key["name"], TABLE, type_="foreignkey")

    if not source_version["nullable"]:
        op.alter_column(
            TABLE,
            COLUMN,
            existing_type=sa.Uuid(as_uuid=True),
            nullable=True,
        )

    foreign_keys = _source_version_foreign_keys()
    if not any(fk.get("referred_table") == "preprocessed_datasets" for fk in foreign_keys):
        op.create_foreign_key(
            CONSTRAINT,
            TABLE,
            "preprocessed_datasets",
            [COLUMN],
            ["id"],
            ondelete="SET NULL",
        )

    indexes = {index["name"] for index in sa.inspect(op.get_bind()).get_indexes(TABLE)}
    if INDEX not in indexes:
        op.create_index(INDEX, TABLE, [COLUMN], unique=False)


def downgrade() -> None:
    for foreign_key in _source_version_foreign_keys():
        op.drop_constraint(foreign_key["name"], TABLE, type_="foreignkey")

    indexes = {index["name"] for index in sa.inspect(op.get_bind()).get_indexes(TABLE)}
    if INDEX in indexes:
        op.drop_index(INDEX, table_name=TABLE)

    op.alter_column(
        TABLE,
        COLUMN,
        existing_type=sa.Uuid(as_uuid=True),
        nullable=False,
    )
    op.create_foreign_key(
        CONSTRAINT,
        TABLE,
        "datasets",
        [COLUMN],
        ["id"],
        ondelete="RESTRICT",
    )
