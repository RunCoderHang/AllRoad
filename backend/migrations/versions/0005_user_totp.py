"""user optional TOTP second factor

Revision ID: 0005_user_totp
Revises: 0004_model_attempts_budget
Create Date: 2026-12-23
"""
from alembic import op

revision = "0005_user_totp"
down_revision = "0004_model_attempts_budget"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql("ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_enabled boolean NOT NULL DEFAULT false")
    bind.exec_driver_sql("ALTER TABLE users ADD COLUMN IF NOT EXISTS totp_secret_enc text")


def downgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql("ALTER TABLE users DROP COLUMN IF EXISTS totp_secret_enc")
    bind.exec_driver_sql("ALTER TABLE users DROP COLUMN IF EXISTS totp_enabled")
