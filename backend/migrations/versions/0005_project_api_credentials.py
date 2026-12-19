"""Add hashed project API credentials for self-hosted private trace access."""

import sqlalchemy as sa
from alembic import op

revision = "0005_project_api_credentials"
down_revision = "0004_event_trace_id"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("projects", sa.Column("api_key_hash", sa.String(length=64), nullable=True))
    op.create_index(
        "ix_projects_api_key_hash", "projects", ["api_key_hash"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_projects_api_key_hash", table_name="projects")
    op.drop_column("projects", "api_key_hash")
