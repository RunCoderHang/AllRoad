#!/usr/bin/env bash
set -euo pipefail
# AllRoad M1 · Epic B 服务器端：安装 alembic 依赖 + 执行迁移 + 校验表/RLS
# 用法（在服务器仓库工作目录下执行）：
#   bash deploy/sprint1-B-migrate.sh

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$ROOT/backend"

cd "$BACKEND"

[ -d .venv ] || python3 -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

echo ">>> 执行迁移 alembic upgrade head ..."
alembic upgrade head

echo ">>> 校验表 / 物化视图 / RLS ..."
python - <<'PYCHECK'
from sqlalchemy import create_engine, text

from app.config import get_settings

settings = get_settings()
engine = create_engine(settings.database_url)

with engine.connect() as conn:
    tables = conn.execute(
        text("select tablename from pg_tables where schemaname='public' order by 1")
    ).fetchall()
    matviews = conn.execute(text("select matviewname from pg_matviews order by 1")).fetchall()
    policies = conn.execute(
        text("select count(*) from pg_policies where schemaname='public'")
    ).scalar()

print("tables:", len(tables))
for row in tables:
    print("  -", row[0])
print("matviews:", [row[0] for row in matviews])
print("rls_policies:", policies)
PYCHECK

echo ">>> 完成。预期：tables=23（22 业务表 + alembic_version，含 agents/skills/agent_skills/user_agent_favorites）、matviews=2、rls_policies=19。"
echo ">>> 若缺上述表或 policies<19，请贴回错误信息。"