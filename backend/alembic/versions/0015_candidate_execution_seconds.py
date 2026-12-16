"""Store candidate-level elapsed execution duration."""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0015_candidate_execution_seconds"
down_revision: Union[str, None] = "0014_mlflow_run_refs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade() -> None:
    op.add_column("experiments", sa.Column("execution_seconds", sa.Float(), nullable=True))

def downgrade() -> None:
    op.drop_column("experiments", "execution_seconds")
