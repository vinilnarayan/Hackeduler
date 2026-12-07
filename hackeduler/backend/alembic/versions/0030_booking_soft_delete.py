"""Admin can delete (and restore) a booking: it is hidden everywhere but nothing is erased.
Three nullable columns on bookings; existing rows are untouched. Idempotent (IF NOT EXISTS).

Revision ID: 0030
Revises: 0029
"""
from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE bookings ADD COLUMN IF NOT EXISTS deleted_at TIMESTAMPTZ;
        ALTER TABLE bookings ADD COLUMN IF NOT EXISTS deleted_by UUID REFERENCES users(id);
        ALTER TABLE bookings ADD COLUMN IF NOT EXISTS deleted_reason TEXT;
        CREATE INDEX IF NOT EXISTS ix_bookings_deleted_at ON bookings (deleted_at) WHERE deleted_at IS NOT NULL;
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_bookings_deleted_at")
    op.execute("ALTER TABLE bookings DROP COLUMN IF EXISTS deleted_reason, DROP COLUMN IF EXISTS deleted_by, DROP COLUMN IF EXISTS deleted_at")
