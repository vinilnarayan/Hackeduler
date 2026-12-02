"""Bookings: admin's "suitable to scan" decision (Yes / No / not decided).

One nullable boolean. NULL means "not decided yet", which is what every existing booking keeps, so no existing data changes
and nothing is guessed from the product or implementation. Idempotent.

Revision ID: 0027
Revises: 0026
"""
from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE bookings ADD COLUMN IF NOT EXISTS suitable_to_scan BOOLEAN;")


def downgrade() -> None:
    op.execute("ALTER TABLE bookings DROP COLUMN IF EXISTS suitable_to_scan;")
