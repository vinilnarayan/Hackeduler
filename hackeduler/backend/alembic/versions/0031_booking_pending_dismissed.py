"""Admin can dismiss a booking from the engineers' "pending action" lists (no action needed: test / project work).
Three nullable columns on bookings; the booking itself is not changed. Idempotent (IF NOT EXISTS).

Revision ID: 0031
Revises: 0030
"""
from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE bookings ADD COLUMN IF NOT EXISTS pending_dismissed_at TIMESTAMPTZ;
        ALTER TABLE bookings ADD COLUMN IF NOT EXISTS pending_dismissed_by UUID REFERENCES users(id);
        ALTER TABLE bookings ADD COLUMN IF NOT EXISTS pending_dismissed_reason TEXT;
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE bookings DROP COLUMN IF EXISTS pending_dismissed_reason, DROP COLUMN IF EXISTS pending_dismissed_by, DROP COLUMN IF EXISTS pending_dismissed_at")
