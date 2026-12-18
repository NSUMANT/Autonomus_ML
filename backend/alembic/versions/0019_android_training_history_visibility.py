"""Keep Android training history dismissal independent from web monitoring."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0019_android_training_history"
down_revision: Union[str, None] = "0018_training_cancelling"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("training_jobs", sa.Column(
        "android_history_visible", sa.Boolean(), nullable=False, server_default=sa.true()
    ))


def downgrade() -> None:
    op.drop_column("training_jobs", "android_history_visible")
