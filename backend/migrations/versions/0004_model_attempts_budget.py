"""model attempt stats + daily cost budget

Revision ID: 0004_model_attempts_budget
Revises: 0003_session_revocation_ttl
Create Date: 2026-12-23
"""
from alembic import op

revision = "0004_model_attempts_budget"
down_revision = "0003_session_revocation_ttl"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql(
        "ALTER TABLE users ADD COLUMN IF NOT EXISTS daily_cost_budget numeric(12, 6)"
    )
    bind.exec_driver_sql(
        """
        CREATE TABLE IF NOT EXISTS model_attempts (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            conversation_id uuid REFERENCES conversations(id) ON DELETE SET NULL,
            model_id uuid,
            model_key varchar(200) NOT NULL,
            outcome varchar(16) NOT NULL,
            error_code varchar(64),
            fallback_used boolean NOT NULL DEFAULT false,
            created_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    bind.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_model_attempts_user_created "
        "ON model_attempts (user_id, created_at)"
    )
    bind.exec_driver_sql("ALTER TABLE model_attempts ENABLE ROW LEVEL SECURITY")
    bind.exec_driver_sql("DROP POLICY IF EXISTS p_model_attempts_owner ON model_attempts")
    bind.exec_driver_sql(
        "CREATE POLICY p_model_attempts_owner ON model_attempts "
        "USING (user_id = current_setting('app.user_id', true)::uuid)"
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql("DROP TABLE IF EXISTS model_attempts")
    bind.exec_driver_sql("ALTER TABLE users DROP COLUMN IF EXISTS daily_cost_budget")
