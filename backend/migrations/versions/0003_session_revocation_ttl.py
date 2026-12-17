"""session revocation reason + ttl_days

Revision ID: 0003_session_revocation_ttl
Revises: 0002_single_user_guards
Create Date: 2026-12-17
"""
from alembic import op

revision = "0003_session_revocation_ttl"
down_revision = "0002_single_user_guards"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    # 吊销原因：区分「轮换」与「登出/设备吊销/改密」，避免复用检测误伤其它设备
    bind.exec_driver_sql("ALTER TABLE sessions ADD COLUMN IF NOT EXISTS revoked_reason text")
    # 签发时使用的 refresh TTL（天）：轮换时直接继承，避免用时间差反推
    bind.exec_driver_sql("ALTER TABLE sessions ADD COLUMN IF NOT EXISTS ttl_days integer")
    # 历史会话回填：按 expires_at - created_at 估算并限制在 1..365
    bind.exec_driver_sql(
        """
        UPDATE sessions
        SET ttl_days = GREATEST(
            1,
            LEAST(365, ROUND(EXTRACT(EPOCH FROM (expires_at - created_at)) / 86400.0)::int)
        )
        WHERE ttl_days IS NULL
        """
    )
    bind.exec_driver_sql("ALTER TABLE sessions ALTER COLUMN ttl_days SET DEFAULT 1")
    bind.exec_driver_sql("ALTER TABLE sessions ALTER COLUMN ttl_days SET NOT NULL")
    # 历史已吊销会话统一视为 rotated，保持原有「旧令牌复用」语义
    bind.exec_driver_sql(
        "UPDATE sessions SET revoked_reason = 'rotated' WHERE revoked IS TRUE AND revoked_reason IS NULL"
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql("ALTER TABLE sessions DROP COLUMN IF EXISTS ttl_days")
    bind.exec_driver_sql("ALTER TABLE sessions DROP COLUMN IF EXISTS revoked_reason")
