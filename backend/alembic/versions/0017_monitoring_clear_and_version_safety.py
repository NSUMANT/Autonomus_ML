"""Persist monitoring visibility and make model version numbers unique."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0017_monitoring_clear_version_safety"
down_revision: Union[str, None] = "0016_monitoring_retraining"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("training_jobs", sa.Column(
        "monitoring_visible", sa.Boolean(), nullable=False, server_default=sa.true()
    ))
    op.add_column("operational_events", sa.Column(
        "activity_visible", sa.Boolean(), nullable=False, server_default=sa.true()
    ))
    op.add_column("operational_events", sa.Column(
        "notification_visible", sa.Boolean(), nullable=False, server_default=sa.true()
    ))
    op.create_unique_constraint(
        "uq_model_versions_model_version", "model_versions", ["model_id", "version_number"]
    )
    op.create_unique_constraint(
        "uq_model_versions_experiment_id", "model_versions", ["experiment_id"]
    )


def downgrade() -> None:
    op.drop_constraint("uq_model_versions_model_version", "model_versions", type_="unique")
    op.drop_constraint("uq_model_versions_experiment_id", "model_versions", type_="unique")
    op.drop_column("operational_events", "notification_visible")
    op.drop_column("operational_events", "activity_visible")
    op.drop_column("training_jobs", "monitoring_visible")
