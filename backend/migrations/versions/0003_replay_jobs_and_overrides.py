"""Add durable replay jobs and append-only branch override artifacts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003_replay_jobs_and_overrides"
down_revision = "0002_event_redaction_flag"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "branch_overrides" not in tables:
        op.create_table(
            "branch_overrides",
            sa.Column("branch_id", sa.String(80), sa.ForeignKey("branches.id"), primary_key=True),
            sa.Column("target_fingerprint", sa.String(64), nullable=False),
            sa.Column("replacement", postgresql.JSONB(), nullable=False),
            sa.Column("replacement_hash", sa.String(64), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )
    if "replay_jobs" not in tables:
        op.create_table(
            "replay_jobs",
            sa.Column("id", sa.String(80), primary_key=True),
            sa.Column("job_type", sa.String(40), nullable=False),
            sa.Column("idempotency_key", sa.String(64), nullable=False, unique=True),
            sa.Column("status", sa.String(20), nullable=False),
            sa.Column("payload", postgresql.JSONB(), nullable=False),
            sa.Column("result", postgresql.JSONB()),
            sa.Column("error", sa.Text()),
            sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("max_attempts", sa.Integer(), nullable=False, server_default="3"),
            sa.Column("lease_expires_at", sa.DateTime(timezone=True)),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        )
        op.create_index("ix_replay_jobs_status", "replay_jobs", ["status"])
        op.create_index("ix_replay_jobs_lease_expires_at", "replay_jobs", ["lease_expires_at"])
    op.execute("""
        CREATE OR REPLACE FUNCTION prevent_override_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'AgentFlight branch overrides are append-only';
        END;
        $$ LANGUAGE plpgsql
    """)
    op.execute("""
        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM pg_trigger WHERE tgname = 'branch_overrides_append_only'
            ) THEN
                CREATE TRIGGER branch_overrides_append_only
                BEFORE UPDATE OR DELETE ON branch_overrides
                FOR EACH ROW EXECUTE FUNCTION prevent_override_mutation();
            END IF;
        END $$;
    """)


def downgrade():
    op.execute("DROP TRIGGER IF EXISTS branch_overrides_append_only ON branch_overrides")
    op.execute("DROP FUNCTION IF EXISTS prevent_override_mutation()")
    inspector = sa.inspect(op.get_bind())
    tables = set(inspector.get_table_names())
    if "replay_jobs" in tables:
        op.drop_index("ix_replay_jobs_status", table_name="replay_jobs")
        op.drop_index("ix_replay_jobs_lease_expires_at", table_name="replay_jobs")
        op.drop_table("replay_jobs")
    if "branch_overrides" in tables:
        op.drop_table("branch_overrides")
