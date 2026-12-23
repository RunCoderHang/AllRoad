#!/usr/bin/env bash
set -euo pipefail
# AllRoad 数据库备份：docker 容器 allroad-pg（或本机 pg_dump）导出 custom 格式，默认保留 14 天。
# 用法：bash deploy/backup-db.sh
# 恢复：docker exec -i allroad-pg pg_restore -U allroad -d allroad --clean --if-exists < /data/backups/allroad/allroad-YYYYmmdd-HHMMSS.dump

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="${ENV_FILE:-$ROOT/backend/.env}"
BACKUP_DIR="${BACKUP_DIR:-/data/backups/allroad}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
PG_CONTAINER="${PG_CONTAINER:-allroad-pg}"

DB_URL="$(grep -E '^DATABASE_URL=' "$ENV_FILE" | head -1 | cut -d= -f2-)"
if [ -z "$DB_URL" ]; then
  echo "DATABASE_URL not found in $ENV_FILE" >&2
  exit 1
fi

eval "$(python3 - "$DB_URL" <<'PY'
import shlex, sys, urllib.parse as u
p = u.urlparse(sys.argv[1].replace("+psycopg", ""))
print("DB_USER=" + shlex.quote(p.username or ""))
print("DB_PASS=" + shlex.quote(p.password or ""))
print("DB_NAME=" + shlex.quote((p.path or "").lstrip("/")))
PY
)"

mkdir -p "$BACKUP_DIR"
TS="$(date +%Y%m%d-%H%M%S)"
OUT="$BACKUP_DIR/allroad-$TS.dump"
TMP="$OUT.tmp"

if docker ps --format '{{.Names}}' 2>/dev/null | grep -qx "$PG_CONTAINER"; then
  docker exec -e PGPASSWORD="$DB_PASS" "$PG_CONTAINER" pg_dump -h 127.0.0.1 -U "$DB_USER" -d "$DB_NAME" -Fc > "$TMP"
elif command -v pg_dump >/dev/null 2>&1; then
  PGPASSWORD="$DB_PASS" pg_dump -h 127.0.0.1 -U "$DB_USER" -d "$DB_NAME" -Fc > "$TMP"
else
  echo "pg_dump not available (no docker container $PG_CONTAINER and no local pg_dump)" >&2
  exit 1
fi

if [ ! -s "$TMP" ]; then
  echo "backup file is empty" >&2
  rm -f "$TMP"
  exit 1
fi
mv "$TMP" "$OUT"
chmod 600 "$OUT"
find "$BACKUP_DIR" -maxdepth 1 -name 'allroad-*.dump' -type f -mtime +"$RETENTION_DAYS" -delete
echo "$(date -Is) backup ok: $OUT ($(du -h "$OUT" | cut -f1))"
