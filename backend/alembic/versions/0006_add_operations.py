"""Add preprocessing_operations table and session cursor.

Revision ID: 0006_add_operations
Revises: 0005_add_preprocessing_sessions
Create Date: 2026-12-09
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006_add_operations"
down_revision: Union[str, None] = "0005_add_preprocessing_sessions"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "preprocessing_sessions",
        sa.Column("current_cursor_index", sa.Integer(), nullable=False, server_default="-1"),
    )
    op.create_table(
        "preprocessing_operations",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "user_id", sa.Uuid(as_uuid=True), nullable=False
        ),
        sa.Column(
            "source_dataset_id", sa.Uuid(as_uuid=True), nullable=False
        ),
        sa.Column(
            "session_id", sa.Uuid(as_uuid=True), nullable=False
        ),
        sa.Column("operation", sa.String(length=100), nullable=False),
        sa.Column("column", sa.String(length=255), nullable=True),
        sa.Column("parameters", sa.JSON(), nullable=False),
        sa.Column("step_id", sa.String(length=255), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False, default=0),
        sa.Column("status", sa.String(length=20), nullable=False, default="applied"),
        sa.Column("rows_before", sa.Integer(), nullable=True),
        sa.Column("cols_before", sa.Integer(), nullable=True),
        sa.Column("rows_after", sa.Integer(), nullable=True),
        sa.Column("cols_after", sa.Integer(), nullable=True),
        sa.Column("report", sa.JSON(), nullable=True),
        sa.Column(
            "executed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("undone_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reapplied_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["session_id"], ["preprocessing_sessions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["source_dataset_id"], ["datasets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_preprocessing_operations_session_id"),
        "preprocessing_operations",
        ["session_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_preprocessing_operations_user_id"),
        "preprocessing_operations",
        ["user_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_preprocessing_operations_source_dataset_id"),
        "preprocessing_operations",
        ["source_dataset_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_preprocessing_operations_source_dataset_id"), table_name="preprocessing_operations")
    op.drop_index(op.f("ix_preprocessing_operations_user_id"), table_name="preprocessing_operations")
    op.drop_index(op.f("ix_preprocessing_operations_session_id"), table_name="preprocessing_operations")
    op.drop_table("preprocessing_operations")
    op.drop_column("preprocessing_sessions", "current_cursor_index")
