"""single-user guards: single-user unique index + knowledge_retrievals RLS

Revision ID: 0002_single_user_guards
Revises: 0001_initial_schema
Create Date: 2026-12-13
"""
from alembic import op

revision = "0002_single_user_guards"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    # 单账号兜底：禁止出现第二个 users 行（并发 bootstrap 的最终防线）
    bind.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS uq_single_user ON users ((true))")
    # knowledge_retrievals 补 RLS
    bind.exec_driver_sql("ALTER TABLE knowledge_retrievals ENABLE ROW LEVEL SECURITY")
    bind.exec_driver_sql(
        "DROP POLICY IF EXISTS p_knowledge_retrievals_owner ON knowledge_retrievals"
    )
    bind.exec_driver_sql(
        "CREATE POLICY p_knowledge_retrievals_owner ON knowledge_retrievals "
        "USING (user_id = current_setting('app.user_id', true)::uuid)"
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql(
        "DROP POLICY IF EXISTS p_knowledge_retrievals_owner ON knowledge_retrievals"
    )
    bind.exec_driver_sql("ALTER TABLE knowledge_retrievals DISABLE ROW LEVEL SECURITY")
    bind.exec_driver_sql("DROP INDEX IF EXISTS uq_single_user")