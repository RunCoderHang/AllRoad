#!/usr/bin/env bash
set -euo pipefail
# AllRoad M1 · Epic A 服务器端：安装依赖 + 生成 .env + 自检 /healthz
# 用法（在服务器仓库工作目录下执行）：
#   DB_PASSWORD='你的PG密码' bash deploy/sprint1-A-setup.sh
# 说明：源码来自 git；本脚本只负责环境安装与健康检查，.env 不进版本库。

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND="$ROOT/backend"
DB_PASSWORD="${DB_PASSWORD:-CHANGE_ME_DB_PASSWORD}"

cd "$BACKEND"

# 1) venv + 依赖（清华源）
[ -d .venv ] || python3 -m venv .venv
# shellcheck disable=SC1091
source .venv/bin/activate
python -m pip install -U pip -i https://pypi.tuna.tsinghua.edu.cn/simple
python -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# 2) 生成 .env（若不存在）
if [ ! -f .env ]; then
  JWT_SECRET="$(openssl rand -base64 32)"
  JWT_REFRESH_SECRET="$(openssl rand -base64 32)"
  ENCRYPTION_KEY="$(openssl rand -base64 32)"
  sed -e "s|CHANGE_ME_DB_PASSWORD|${DB_PASSWORD}|" \
      -e "s|^JWT_SECRET=.*|JWT_SECRET=${JWT_SECRET}|" \
      -e "s|^JWT_REFRESH_SECRET=.*|JWT_REFRESH_SECRET=${JWT_REFRESH_SECRET}|" \
      -e "s|^ENCRYPTION_KEY=.*|ENCRYPTION_KEY=${ENCRYPTION_KEY}|" \
      .env.example > .env
  chmod 600 .env
  echo ">>> 已生成 backend/.env（随机密钥）；若未传 DB_PASSWORD 请手动改 DATABASE_URL"
else
  echo ">>> backend/.env 已存在，跳过"
fi

# 3) 自检 /healthz
echo ">>> 启动服务自检 /healthz ..."
uvicorn app.main:app --host 127.0.0.1 --port 8000 >/tmp/allroad_health.log 2>&1 &
UV_PID=$!
sleep 4
python - <<'PYCHECK'
import urllib.error
import urllib.request

try:
    resp = urllib.request.urlopen("http://127.0.0.1:8000/healthz", timeout=5)
    print("HTTP", resp.status, resp.read().decode())
except urllib.error.HTTPError as exc:
    print("HTTP", exc.code, exc.read().decode())
except Exception as exc:  # noqa: BLE001
    print("healthz error:", exc)
PYCHECK
kill "$UV_PID" 2>/dev/null || true
wait "$UV_PID" 2>/dev/null || true

echo ">>> 完成。若 db/redis 非 ok：检查 .env 的 DATABASE_URL 密码与 PG/Redis 状态（docker ps）。"
