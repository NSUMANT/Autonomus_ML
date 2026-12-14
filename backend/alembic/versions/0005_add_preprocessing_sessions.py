"""Add preprocessing_sessions table.

Revision ID: 0005_add_preprocessing_sessions
Revises: 0004_add_preprocessing_jobs
Create Date: 2026-12-09
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0005_add_preprocessing_sessions"
down_revision: Union[str, None] = "0004_add_preprocessing_jobs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "preprocessing_sessions",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source_dataset_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("active_steps", sa.JSON(), nullable=False),
        sa.Column("undone_steps", sa.JSON(), nullable=False),
        sa.Column("history", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["source_dataset_id"], ["datasets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "source_dataset_id", name="uq_preprocessing_sessions_user_dataset"),
    )
    op.create_index(op.f("ix_preprocessing_sessions_source_dataset_id"), "preprocessing_sessions", ["source_dataset_id"], unique=False)
    op.create_index(op.f("ix_preprocessing_sessions_user_id"), "preprocessing_sessions", ["user_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_preprocessing_sessions_user_id"), table_name="preprocessing_sessions")
    op.drop_index(op.f("ix_preprocessing_sessions_source_dataset_id"), table_name="preprocessing_sessions")
    op.drop_table("preprocessing_sessions")
