"""Add the persisted cancelling state for training jobs."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0018_training_cancelling"
down_revision: Union[str, None] = "0017_monitoring_clear_version_safety"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # PostgreSQL enum values cannot be removed safely on downgrade. Keeping the
    # value is backward compatible with older application versions, which only
    # query known active and terminal states.
    op.execute("ALTER TYPE job_status_enum ADD VALUE IF NOT EXISTS 'cancelling'")
    op.add_column("training_jobs", sa.Column("worker_pid", sa.Integer(), nullable=True))
    op.add_column("training_jobs", sa.Column("worker_token", sa.String(length=64), nullable=True))


def downgrade() -> None:
    op.drop_column("training_jobs", "worker_token")
    op.drop_column("training_jobs", "worker_pid")
