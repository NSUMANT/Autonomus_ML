"""Widen preprocessed_datasets.storage_key to fit generated keys.

Revision ID: 0003_preprocessed_storage_key
Revises: 0002_training_experiments_models
Create Date: 2026-12-03
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_preprocessed_storage_key"
down_revision: Union[str, None] = "0002_training_experiments_models"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.alter_column(
        "preprocessed_datasets",
        "storage_key",
        existing_type=sa.String(length=80),
        type_=sa.String(length=255),
        existing_nullable=False,
    )


def downgrade() -> None:
    op.alter_column(
        "preprocessed_datasets",
        "storage_key",
        existing_type=sa.String(length=255),
        type_=sa.String(length=80),
        existing_nullable=False,
    )
