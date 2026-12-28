"""Keep model version numbers monotonic when the newest version is deleted."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0020_model_version_sequence"
down_revision: Union[str, None] = "0019_android_training_history"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "models",
        sa.Column("next_version_number", sa.Integer(), nullable=False, server_default="1"),
    )
    op.execute(sa.text(
        "UPDATE models SET next_version_number = COALESCE(("
        "SELECT MAX(model_versions.version_number) + 1 FROM model_versions "
        "WHERE model_versions.model_id = models.id), 1)"
    ))


def downgrade() -> None:
    op.drop_column("models", "next_version_number")
