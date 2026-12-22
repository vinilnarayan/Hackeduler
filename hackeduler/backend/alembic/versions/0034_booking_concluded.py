"""Marker for "concluded but not completed" bookings: three new nullable columns on bookings. Existing rows and data are
untouched. Idempotent.

Revision ID: 0034
Revises: 0033
"""
from alembic import op

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE bookings ADD COLUMN IF NOT EXISTS concluded_at TIMESTAMPTZ")
    op.execute("ALTER TABLE bookings ADD COLUMN IF NOT EXISTS concluded_by UUID REFERENCES users(id)")
    op.execute("ALTER TABLE bookings ADD COLUMN IF NOT EXISTS concluded_note TEXT")


def downgrade() -> None:
    op.execute("ALTER TABLE bookings DROP COLUMN IF EXISTS concluded_note")
    op.execute("ALTER TABLE bookings DROP COLUMN IF EXISTS concluded_by")
    op.execute("ALTER TABLE bookings DROP COLUMN IF EXISTS concluded_at")
