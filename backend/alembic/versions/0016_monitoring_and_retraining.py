"""Persist monitoring events/drift and identify retraining jobs."""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0016_monitoring_retraining"
down_revision: Union[str, None] = "0015_candidate_execution_seconds"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("training_jobs", sa.Column("job_type", sa.String(length=20), server_default="initial", nullable=False))
    op.add_column("training_jobs", sa.Column("source_model_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_training_jobs_source_model_id_models", "training_jobs", "models", ["source_model_id"], ["id"], ondelete="SET NULL")
    op.create_index("ix_training_jobs_source_model_id", "training_jobs", ["source_model_id"])

    op.create_table(
        "operational_events",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("event_type", sa.String(length=60), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.String(length=1000), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False, server_default="info"),
        sa.Column("entity_type", sa.String(length=40), nullable=True),
        sa.Column("entity_id", sa.String(length=36), nullable=True),
        sa.Column("is_notification", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.UniqueConstraint("user_id", "event_type", "entity_id", name="uq_operational_event_entity"),
    )
    op.create_index("ix_operational_events_user_id", "operational_events", ["user_id"])
    op.create_index("ix_operational_events_created_at", "operational_events", ["created_at"])

    op.create_table(
        "drift_reports",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("model_id", sa.Uuid(), nullable=False),
        sa.Column("reference_dataset_id", sa.Uuid(), nullable=False),
        sa.Column("current_dataset_id", sa.Uuid(), nullable=False),
        sa.Column("current_version_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["model_id"], ["models.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reference_dataset_id"], ["datasets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["current_dataset_id"], ["datasets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["current_version_id"], ["preprocessed_datasets.id"], ondelete="SET NULL"),
    )
    op.create_index("ix_drift_reports_user_id", "drift_reports", ["user_id"])
    op.create_index("ix_drift_reports_model_id", "drift_reports", ["model_id"])


def downgrade() -> None:
    op.drop_index("ix_drift_reports_model_id", table_name="drift_reports")
    op.drop_index("ix_drift_reports_user_id", table_name="drift_reports")
    op.drop_table("drift_reports")
    op.drop_index("ix_operational_events_created_at", table_name="operational_events")
    op.drop_index("ix_operational_events_user_id", table_name="operational_events")
    op.drop_table("operational_events")
    op.drop_index("ix_training_jobs_source_model_id", table_name="training_jobs")
    op.drop_constraint("fk_training_jobs_source_model_id_models", "training_jobs", type_="foreignkey")
    op.drop_column("training_jobs", "source_model_id")
    op.drop_column("training_jobs", "job_type")
