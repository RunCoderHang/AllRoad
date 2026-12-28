#!/usr/bin/env bash
# 本地统一检查脚本：与 GitHub Actions CI 保持同一门禁。
# 用法：bash deploy/ci-check.sh [--full]
#   --full 额外执行前端生产构建（默认只做 typecheck，速度更快）
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
WITH_BUILD=0
if [ "${1:-}" = "--full" ]; then
  WITH_BUILD=1
fi

echo "==> [1/3] Backend: ruff / mypy / pytest"
cd "$ROOT/backend"
if [ -x .venv/bin/python ]; then
  PY=".venv/bin/python"
  RUFF=".venv/bin/ruff"
  MYPY=".venv/bin/mypy"
else
  PY="python3"
  RUFF="ruff"
  MYPY="mypy"
fi
"$RUFF" check app tests scripts
"$MYPY" app
"$PY" -m pytest -q

echo "==> [2/3] CLI: node --test"
cd "$ROOT/apps/cli"
node --test

echo "==> [3/3] Web: typecheck$([ "$WITH_BUILD" = "1" ] && echo " + build" || true)"
cd "$ROOT/apps/web"
if [ -d node_modules ]; then
  npm run typecheck
  if [ "$WITH_BUILD" = "1" ]; then
    NEXT_TELEMETRY_DISABLED=1 npm run build
  fi
else
  echo "跳过 Web 检查：未安装 apps/web/node_modules（请先执行 npm ci；CI 中由 web job 执行）"
fi

echo "==> ALL CHECKS PASSED ✅"
