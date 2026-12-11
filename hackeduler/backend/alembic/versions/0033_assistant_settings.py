"""Settings for the Hackie chat assistant (chat on/off, AI model on/off, provider, encrypted key). One new table, one row; existing
data is untouched. Idempotent.

Revision ID: 0033
Revises: 0032
"""
from alembic import op

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS assistant_settings (
            id SMALLINT PRIMARY KEY,
            chat_enabled BOOLEAN NOT NULL DEFAULT false,
            ai_enabled BOOLEAN NOT NULL DEFAULT false,
            provider TEXT NOT NULL DEFAULT 'anthropic',
            base_url TEXT,
            model TEXT,
            api_key_encrypted TEXT,
            api_key_hint TEXT,
            daily_limit INTEGER NOT NULL DEFAULT 50,
            timeout_seconds INTEGER NOT NULL DEFAULT 30,
            last_test_at TIMESTAMPTZ,
            last_test_ok BOOLEAN,
            last_test_message TEXT,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS assistant_settings")
