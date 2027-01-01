"""Importance (low / medium / high) of an email, for the messages admins send to POCs. One new nullable column on
email_notification_logs; existing rows are untouched. Idempotent.

Revision ID: 0035
Revises: 0034
"""
from alembic import op

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE email_notification_logs ADD COLUMN IF NOT EXISTS importance TEXT")


def downgrade() -> None:
    op.execute("ALTER TABLE email_notification_logs DROP COLUMN IF EXISTS importance")
