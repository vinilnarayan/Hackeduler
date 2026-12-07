"""Days actually utilised per booking and engineer, worked out automatically when a booking is completed.
One new table; existing bookings are untouched (they keep counting their planned days). Idempotent.

Revision ID: 0032
Revises: 0031
"""
from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS booking_utilization (
            booking_id UUID NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
            resource_id UUID NOT NULL REFERENCES security_resources(id),
            planned_days INTEGER NOT NULL,
            utilized_days INTEGER NOT NULL,
            worked_from DATE NOT NULL,
            worked_until DATE NOT NULL,
            worked_dates JSONB NOT NULL DEFAULT '[]'::jsonb,
            recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (booking_id, resource_id)
        );
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS booking_utilization")
