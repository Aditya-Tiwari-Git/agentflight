"""Add an explicit redaction marker to persisted event envelopes."""

from alembic import op

revision = "0002_event_redaction_flag"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    # The initial prototype migration derives its DDL from current metadata.
    # This guard supports both existing v1 databases and fresh databases where
    # create_all may already have seen the new model column.
    op.execute("""
        DO $$ BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'events'
                  AND column_name = 'redaction_applied'
            ) THEN
                ALTER TABLE events
                ADD COLUMN redaction_applied BOOLEAN NOT NULL DEFAULT FALSE;
            END IF;
        END $$;
    """)


def downgrade():
    op.execute("""
        DO $$ BEGIN
            IF EXISTS (
                SELECT 1 FROM information_schema.columns
                WHERE table_schema = current_schema()
                  AND table_name = 'events'
                  AND column_name = 'redaction_applied'
            ) THEN
                ALTER TABLE events DROP COLUMN redaction_applied;
            END IF;
        END $$;
    """)
