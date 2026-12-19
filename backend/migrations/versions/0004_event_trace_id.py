"""Persist each branch event's own OpenTelemetry trace correlation ID."""

import sqlalchemy as sa
from alembic import op

revision = "0004_event_trace_id"
down_revision = "0003_replay_jobs_and_overrides"
branch_labels = None
depends_on = None


def upgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("events")}
    if "trace_id" not in columns:
        op.add_column("events", sa.Column("trace_id", sa.String(80), nullable=True))
        op.execute(
            "UPDATE events SET trace_id = runs.trace_id "
            "FROM runs WHERE events.run_id = runs.id"
        )
        op.alter_column("events", "trace_id", nullable=False)


def downgrade():
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("events")}
    if "trace_id" in columns:
        op.drop_column("events", "trace_id")
