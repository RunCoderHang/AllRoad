#!/usr/bin/env bash
set -euo pipefail
# AllRoad Web 构建 + 部署（本地执行）：Next.js 静态导出 → 打包上传服务器 → 解压到 apps/web/out
# 用法（仓库根目录）：bash deploy/web-deploy.sh [server_host]  默认 root@121.40.40.75

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
HOST="${1:-root@121.40.40.75}"
SSH_OPTS=(-i "$HOME/.ssh/id_ed25519" -o BatchMode=yes -o ConnectTimeout=10)
REMOTE_DIR="/data/opencode-workspace/AllRoad/apps/web"

cd "$ROOT/apps/web"
echo ">>> 安装依赖并构建静态站点 ..."
npm install --no-audit --no-fund
npm run build

echo ">>> 打包 out/ 并上传 ..."
# COPYFILE_DISABLE=1 避免 macOS 生成 AppleDouble（._*）垃圾文件；显式排除 .DS_Store
COPYFILE_DISABLE=1 tar -C out --exclude '._*' --exclude '.DS_Store' -czf /tmp/allroad-web-out.tar.gz .
cat /tmp/allroad-web-out.tar.gz | ssh "${SSH_OPTS[@]}" "$HOST" "mkdir -p '$REMOTE_DIR/out' && rm -rf '$REMOTE_DIR/out'/* '$REMOTE_DIR/out'/.[!.]* 2>/dev/null; tar -xzf - -C '$REMOTE_DIR/out' && echo uploaded && ls '$REMOTE_DIR/out' | head"

echo ">>> 重载 nginx（如配置有变化）..."
ssh "${SSH_OPTS[@]}" "$HOST" 'nginx -t && systemctl reload nginx'

echo ">>> 完成：http://${HOST#*@}/"
