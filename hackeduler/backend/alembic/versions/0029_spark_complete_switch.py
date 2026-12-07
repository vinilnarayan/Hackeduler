"""Spark can mark bookings completed: its own on/off switch (OFF by default). Existing data is not touched.
Idempotent (IF NOT EXISTS).

Revision ID: 0029
Revises: 0028
"""
from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE spark_integration ADD COLUMN IF NOT EXISTS complete_enabled BOOLEAN NOT NULL DEFAULT FALSE")


def downgrade() -> None:
    op.execute("ALTER TABLE spark_integration DROP COLUMN IF EXISTS complete_enabled")
