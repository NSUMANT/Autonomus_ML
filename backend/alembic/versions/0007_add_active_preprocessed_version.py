"""Add active preprocessed version pointer to datasets.

Revision ID: 0007_add_active_preprocessed_version
Revises: 0006_add_operations
Create Date: 2026-12-12
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0007_add_active_preprocessed_version"
down_revision: Union[str, None] = "0006_add_operations"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # This revision id exceeds Alembic's default alembic_version VARCHAR(32).
    # Widen before Alembic records this revision so fresh PostgreSQL installs
    # and databases upgrading from 0006 can advance safely.
    version_columns = {column["name"]: column for column in sa.inspect(op.get_bind()).get_columns("alembic_version")}
    if version_columns.get("version_num", {}).get("type") and getattr(version_columns["version_num"]["type"], "length", 0) < 64:
        op.alter_column("alembic_version", "version_num", type_=sa.String(64), existing_type=version_columns["version_num"]["type"], nullable=False)
    # The column/FK may already exist in databases that were migrated from an
    # earlier copy of this migration with a different revision id. Inspecting
    # first keeps the upgrade safe for both fresh and previously-migrated DBs.
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    column_name = "active_preprocessed_version_id"
    constraint_name = "fk_datasets_active_preprocessed_version_id"

    columns = {column["name"] for column in inspector.get_columns("datasets")}
    if column_name not in columns:
        op.add_column(
            "datasets",
            sa.Column(column_name, sa.Uuid(as_uuid=True), nullable=True),
        )

    foreign_keys = {fk["name"] for fk in inspector.get_foreign_keys("datasets")}
    if constraint_name not in foreign_keys:
        op.create_foreign_key(
            constraint_name,
            "datasets",
            "preprocessed_datasets",
            [column_name],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    op.drop_constraint(
        "fk_datasets_active_preprocessed_version_id",
        "datasets",
        type_="foreignkey",
    )
    op.drop_column("datasets", "active_preprocessed_version_id")
