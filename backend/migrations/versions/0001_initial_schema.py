"""initial schema (from contracts/schema.sql)

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-11-30
"""
import re
from pathlib import Path

from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def _schema_sql() -> str:
    """读取 contracts/schema.sql，去掉外层事务控制（Alembic 已管理事务）。"""
    repo_root = Path(__file__).resolve().parents[3]  # versions -> migrations -> backend -> AllRoad
    schema_path = repo_root / "contracts" / "schema.sql"
    sql = schema_path.read_text(encoding="utf-8")
    return re.sub(r"(?im)^\s*(BEGIN|COMMIT)\s*;\s*$", "", sql)


def upgrade() -> None:
    bind = op.get_bind()
    # 使用底层 psycopg 连接执行多语句 DDL（含 $$ 函数体），避免 prepared-statement 限制
    bind.connection.driver_connection.execute(_schema_sql())


def downgrade() -> None:
    raise NotImplementedError("初始 schema 迁移不支持自动回滚；如需重建请手工处理。")