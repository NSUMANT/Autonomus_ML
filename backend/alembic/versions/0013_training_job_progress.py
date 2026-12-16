"""Add progress, cancellation, logs, and terminal partial/cancelled statuses."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0013_training_job_progress"
down_revision: Union[str, None] = "0012_operation_column_json"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("ALTER TYPE job_status_enum ADD VALUE IF NOT EXISTS 'partially_completed'")
    op.execute("ALTER TYPE job_status_enum ADD VALUE IF NOT EXISTS 'cancelled'")
    op.add_column("training_jobs", sa.Column("progress_percentage", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("training_jobs", sa.Column("current_algorithm", sa.String(100), nullable=True))
    op.add_column("training_jobs", sa.Column("execution_logs", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("training_jobs", sa.Column("cancellation_requested", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("training_jobs", sa.Column("elapsed_seconds", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("training_jobs", "cancellation_requested")
    op.drop_column("training_jobs", "elapsed_seconds")
    op.drop_column("training_jobs", "execution_logs")
    op.drop_column("training_jobs", "current_algorithm")
    op.drop_column("training_jobs", "progress_percentage")
    # PostgreSQL enum values are intentionally retained; safely rebuilding the
    # enum is not possible while older rows may contain them.
