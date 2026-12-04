"""Report history per booking + the Spark report feed settings.

* booking_reports: every report that was shared for a booking (from Spark or by hand), newest = current.
  Existing manual reports are copied in once as the first entry, so nothing is lost and nothing on bookings changes.
* spark_integration: one row with the feed switch, the hashed API key and the allow-lists. The feed is OFF by default.
Idempotent (IF NOT EXISTS / NOT EXISTS).

Revision ID: 0028
Revises: 0027
"""
from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS booking_reports (
            id UUID PRIMARY KEY,
            booking_id UUID NOT NULL REFERENCES bookings(id) ON DELETE CASCADE,
            report_type TEXT NOT NULL,
            report_url TEXT NOT NULL,
            comments TEXT,
            source TEXT NOT NULL DEFAULT 'manual',
            created_by UUID REFERENCES users(id),
            received_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )
    op.execute("CREATE INDEX IF NOT EXISTS ix_booking_reports_booking ON booking_reports (booking_id, received_at DESC);")
    op.execute(
        """
        INSERT INTO booking_reports (id, booking_id, report_type, report_url, comments, source, created_by, received_at)
        SELECT gen_random_uuid(), b.id, b.report_type, b.report_url, b.report_comments, 'manual', b.report_updated_by,
               COALESCE(b.report_shared_at, now())
        FROM bookings b
        WHERE b.report_shared IS TRUE AND b.report_type IS NOT NULL AND b.report_url IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM booking_reports r WHERE r.booking_id = b.id);
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS spark_integration (
            id SMALLINT PRIMARY KEY,
            enabled BOOLEAN NOT NULL DEFAULT FALSE,
            key_hash TEXT,
            key_prefix TEXT,
            key_created_at TIMESTAMPTZ,
            key_last_used_at TIMESTAMPTZ,
            base_url TEXT,
            allowed_ips JSONB NOT NULL DEFAULT '[]'::jsonb,
            allowed_hosts JSONB NOT NULL DEFAULT '["sharepoint.com"]'::jsonb
        );
        """
    )
    op.execute("INSERT INTO spark_integration (id) VALUES (1) ON CONFLICT (id) DO NOTHING;")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS spark_integration;")
    op.execute("DROP TABLE IF EXISTS booking_reports;")
