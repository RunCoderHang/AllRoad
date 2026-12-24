"""mcp external tool servers

Revision ID: 0006_mcp_servers
Revises: 0005_user_totp
Create Date: 2026-12-24
"""
from alembic import op

revision = "0006_mcp_servers"
down_revision = "0005_user_totp"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql(
        """
        CREATE TABLE IF NOT EXISTS mcp_servers (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            owner_user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name text NOT NULL,
            transport text NOT NULL DEFAULT 'stdio',
            command text,
            args jsonb NOT NULL DEFAULT '[]',
            env_enc text,
            url text,
            headers_enc text,
            enabled boolean NOT NULL DEFAULT true,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    bind.exec_driver_sql(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_mcp_servers_owner_name ON mcp_servers (owner_user_id, name)"
    )
    bind.exec_driver_sql("ALTER TABLE mcp_servers ENABLE ROW LEVEL SECURITY")
    bind.exec_driver_sql("DROP POLICY IF EXISTS p_mcp_servers_owner ON mcp_servers")
    bind.exec_driver_sql(
        "CREATE POLICY p_mcp_servers_owner ON mcp_servers "
        "USING (owner_user_id = current_setting('app.user_id', true)::uuid) "
        "WITH CHECK (owner_user_id = current_setting('app.user_id', true)::uuid)"
    )


def downgrade() -> None:
    bind = op.get_bind()
    bind.exec_driver_sql("DROP TABLE IF EXISTS mcp_servers")
