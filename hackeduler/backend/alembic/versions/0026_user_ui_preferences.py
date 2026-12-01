"""Users: personal look of the app (style A/B and light/dark/system).

Two nullable text columns. NULL means "use the organisation default", so every existing user keeps getting the default look
and no existing data changes. Idempotent.

Revision ID: 0026
Revises: 0025
"""
from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS ui_style TEXT;")
    op.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS ui_mode TEXT;")


def downgrade() -> None:
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS ui_mode;")
    op.execute("ALTER TABLE users DROP COLUMN IF EXISTS ui_style;")
