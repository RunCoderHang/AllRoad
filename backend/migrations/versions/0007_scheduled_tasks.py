"""replace one-shot tasks with scheduled tasks + task runs

Revision ID: 0007_scheduled_tasks
Revises: 0006_mcp_servers
Create Date: 2026-12-24
"""
from alembic import op

revision = "0007_scheduled_tasks"
down_revision = "0006_mcp_servers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    # 旧的一次性任务功能已被定时任务取代，直接丢弃旧表与枚举
    bind.exec_driver_sql("DROP TABLE IF EXISTS tasks CASCADE")
    bind.exec_driver_sql("DROP TYPE IF EXISTS task_status")
    bind.exec_driver_sql(
        """
        CREATE TABLE IF NOT EXISTS scheduled_tasks (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name varchar(120) NOT NULL,
            agent_id uuid REFERENCES agents(id) ON DELETE SET NULL,
            model_id uuid,
            prompt text NOT NULL,
            schedule_kind varchar(16) NOT NULL DEFAULT 'daily',
            interval_minutes integer,
            time_of_day varchar(5),
            weekdays jsonb NOT NULL DEFAULT '[]',
            cron_expr varchar(120),
            timezone varchar(64) NOT NULL DEFAULT 'Asia/Shanghai',
            enabled boolean NOT NULL DEFAULT true,
            next_run_at timestamptz,
            last_run_at timestamptz,
            last_status varchar(16),
            last_error text,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    bind.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_scheduled_tasks_user ON scheduled_tasks (user_id)"
    )
    bind.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_scheduled_tasks_due ON scheduled_tasks (enabled, next_run_at)"
    )
    bind.exec_driver_sql("ALTER TABLE scheduled_tasks ENABLE ROW LEVEL SECURITY")
    bind.exec_driver_sql("DROP POLICY IF EXISTS p_scheduled_tasks_owner ON scheduled_tasks")
    bind.exec_driver_sql(
        "CREATE POLICY p_scheduled_tasks_owner ON scheduled_tasks "
        "USING (user_id = current_setting('app.user_id', true)::uuid) "
        "WITH CHECK (user_id = current_setting('app.user_id', true)::uuid)"
    )
    bind.exec_driver_sql(
        """
        CREATE TABLE IF NOT EXISTS task_runs (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            task_id uuid NOT NULL REFERENCES scheduled_tasks(id) ON DELETE CASCADE,
            user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            conversation_id uuid REFERENCES conversations(id) ON DELETE SET NULL,
            status varchar(16) NOT NULL DEFAULT 'running',
            result jsonb,
            error text,
            started_at timestamptz NOT NULL DEFAULT now(),
            finished_at timestamptz
        )
        """
    )
    bind.exec_driver_sql(
        "CREATE INDEX IF NOT EXISTS ix_task_runs_task_started ON task_runs (task_id, started_at DESC)"
    )
    bind.exec_driver_sql("ALTER TABLE task_runs ENABLE ROW LEVEL SECURITY")
    bind.exec_driver_sql("DROP POLICY IF EXISTS p_task_runs_owner ON task_runs")
    bind.exec_driver_sql(
        "CREATE POLICY p_task_runs_owner ON task_runs "
        "USING (user_id = current_setting('app.user_id', true)::uuid) "
        "WITH CHECK (user_id = current_setting('app.user_id', true)::uuid)"
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql("DROP TABLE IF EXISTS task_runs")
    bind.exec_driver_sql("DROP TABLE IF EXISTS scheduled_tasks")
