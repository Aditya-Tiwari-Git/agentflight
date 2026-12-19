"""Initial core event store tables."""
from alembic import op
from app import models  # noqa: F401
from app.db import Base

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    Base.metadata.create_all(bind=op.get_bind())
    op.execute("""
        CREATE FUNCTION prevent_event_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'AgentFlight events are append-only';
        END;
        $$ LANGUAGE plpgsql
    """)
    op.execute("""
        CREATE TRIGGER events_append_only
        BEFORE UPDATE OR DELETE ON events
        FOR EACH ROW EXECUTE FUNCTION prevent_event_mutation()
    """)


def downgrade():
    op.execute("DROP TRIGGER IF EXISTS events_append_only ON events")
    op.execute("DROP FUNCTION IF EXISTS prevent_event_mutation()")
    Base.metadata.drop_all(bind=op.get_bind())
