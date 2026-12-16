"""Store MLflow run references on application candidates."""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = "0014_mlflow_run_refs"
down_revision: Union[str, None] = "0013_training_job_progress"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade() -> None:
    op.add_column("experiments", sa.Column("mlflow_run_id", sa.String(64), nullable=True))
    op.add_column("experiments", sa.Column("mlflow_experiment_id", sa.String(64), nullable=True))
    op.create_unique_constraint("uq_experiments_mlflow_run_id", "experiments", ["mlflow_run_id"])
    op.create_index("ix_experiments_mlflow_experiment_id", "experiments", ["mlflow_experiment_id"])

def downgrade() -> None:
    op.drop_index("ix_experiments_mlflow_experiment_id", table_name="experiments")
    op.drop_constraint("uq_experiments_mlflow_run_id", "experiments", type_="unique")
    op.drop_column("experiments", "mlflow_experiment_id")
    op.drop_column("experiments", "mlflow_run_id")
