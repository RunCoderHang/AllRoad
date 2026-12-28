#!/usr/bin/env bash
# AllRoad 健康巡检脚本（配合 allroad-healthcheck.timer 每 15 分钟运行）。
# 检查：systemd 服务、API /healthz、HTTPS 站点、前端产物、磁盘/内存、最近备份、证书到期、
#       最近一小时 ERROR 日志数量、定时任务积压；异常时按需通过 Webhook 告警。
# 退出码：0=OK/WARN，1=FAIL；报告追加到 $LOG_FILE。
set -uo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
API_URL="${API_URL:-http://127.0.0.1:8000}"
SITE_URL="${SITE_URL:-https://127.0.0.1/}"
LOG_FILE="${LOG_FILE:-/var/log/allroad-health.log}"
STATE_DIR="${STATE_DIR:-/var/lib/allroad-health}"
STATE_FILE="$STATE_DIR/state.json"
BACKUP_DIR="${BACKUP_DIR:-/data/backups/allroad}"
BACKUP_MAX_AGE_HOURS="${BACKUP_MAX_AGE_HOURS:-30}"
DISK_WARN_PCT="${DISK_WARN_PCT:-85}"
CERT_PATH="${CERT_PATH:-/etc/letsencrypt/live/aishawn.cn/cert.pem}"
CERT_WARN_DAYS="${CERT_WARN_DAYS:-14}"
LOG_ERROR_THRESHOLD="${LOG_ERROR_THRESHOLD:-20}"
APP_LOG="${APP_LOG:-/var/log/allroad-api.log}"
PG_CONTAINER="${PG_CONTAINER:-allroad-pg}"
RUN_SYSTEMD_CHECKS="${RUN_SYSTEMD_CHECKS:-1}"
ALERT_WEBHOOK_URL="${ALERT_WEBHOOK_URL:-}"
ALERT_WEBHOOK_TYPE="${ALERT_WEBHOOK_TYPE:-wecom}"

FAILS=()
WARNS=()
NOTES=()
add_fail() { FAILS+=("$1"); }
add_warn() { WARNS+=("$1"); }

# ---------- 1. systemd 服务 ----------
if [ "$RUN_SYSTEMD_CHECKS" = "1" ] && command -v systemctl >/dev/null 2>&1; then
  for pair in "api:allroad-api" "nginx:nginx" "backup_timer:allroad-backup.timer"; do
    label="${pair%%:*}"
    unit="${pair#*:}"
    if systemctl is-active --quiet "$unit"; then
      NOTES+=("${label}=active")
    else
      add_fail "service: ${unit} 未运行"
    fi
  done
fi

# ---------- 2. API /healthz ----------
health_json="$(curl -sf --max-time 5 "${API_URL}/healthz" 2>/dev/null || true)"
if [ -z "$health_json" ]; then
  add_fail "api: ${API_URL}/healthz 无响应"
elif printf '%s' "$health_json" | grep -q '"db":"ok"' && printf '%s' "$health_json" | grep -q '"redis":"ok"'; then
  NOTES+=("api=ok")
else
  add_fail "api: /healthz 返回异常：${health_json}"
fi

# ---------- 3. HTTPS 站点 ----------
site_code="$(curl -sk -o /dev/null -w '%{http_code}' --max-time 8 "$SITE_URL" 2>/dev/null || echo 000)"
if [ "$site_code" = "200" ]; then
  NOTES+=("site=200")
else
  add_fail "site: ${SITE_URL} 返回 ${site_code:-000}"
fi

# ---------- 4. 前端产物 ----------
if [ -f "$ROOT/apps/web/out/index.html" ]; then
  NOTES+=("web=ok")
else
  add_fail "web: 缺少 ${ROOT}/apps/web/out/index.html"
fi

# ---------- 5. 磁盘 / 内存 ----------
disk_pct="$(df -P / | awk 'NR==2 {gsub(/%/, "", $5); print $5}')"
if [ -n "$disk_pct" ] && [ "$disk_pct" -ge "$DISK_WARN_PCT" ] 2>/dev/null; then
  add_warn "disk: / 使用率 ${disk_pct}% ≥ ${DISK_WARN_PCT}%"
else
  NOTES+=("disk=${disk_pct:-?}%")
fi
mem_avail="$(free 2>/dev/null | awk '/^Mem:/ {if ($2 > 0) printf "%d", $7 * 100 / $2}')"
if [ -n "$mem_avail" ] && [ "$mem_avail" -lt 10 ] 2>/dev/null; then
  add_warn "memory: 可用内存仅 ${mem_avail}%"
else
  NOTES+=("mem_avail=${mem_avail:-?}%")
fi

# ---------- 6. 最近数据库备份 ----------
latest_backup="$(ls -1t "${BACKUP_DIR}"/allroad-*.dump 2>/dev/null | head -1 || true)"
if [ -z "$latest_backup" ]; then
  add_fail "backup: ${BACKUP_DIR} 下未找到备份文件"
else
  backup_mtime="$(stat -c %Y "$latest_backup" 2>/dev/null || echo 0)"
  backup_age_h=$(( ( $(date +%s) - backup_mtime ) / 3600 ))
  if [ "$backup_age_h" -gt "$BACKUP_MAX_AGE_HOURS" ]; then
    add_fail "backup: 最近备份已 ${backup_age_h} 小时（阈值 ${BACKUP_MAX_AGE_HOURS}h）"
  else
    NOTES+=("backup=${backup_age_h}h")
  fi
fi

# ---------- 7. 证书到期 ----------
if [ -f "$CERT_PATH" ] && command -v openssl >/dev/null 2>&1; then
  if openssl x509 -in "$CERT_PATH" -checkend $(( CERT_WARN_DAYS * 86400 )) >/dev/null 2>&1; then
    NOTES+=("cert=ok")
  else
    add_warn "cert: ${CERT_PATH} 将在 ${CERT_WARN_DAYS} 天内到期"
  fi
fi

# ---------- 8. 最近一小时 ERROR 日志 ----------
if [ -f "$APP_LOG" ]; then
  current_hour="$(date '+%Y-%m-%d %H')"
  err_cnt="$(grep "^${current_hour}:" "$APP_LOG" 2>/dev/null | grep -c " ERROR " || true)"
  err_cnt="${err_cnt:-0}"
  if [ "$err_cnt" -ge "$LOG_ERROR_THRESHOLD" ] 2>/dev/null; then
    add_warn "logs: 最近一小时 ERROR 日志 ${err_cnt} 条（阈值 ${LOG_ERROR_THRESHOLD}）"
  else
    NOTES+=("errors_1h=${err_cnt}")
  fi
fi

# ---------- 9. 定时任务积压 ----------
if [ "$RUN_SYSTEMD_CHECKS" = "1" ] && command -v docker >/dev/null 2>&1; then
  overdue="$(docker exec "$PG_CONTAINER" psql -U allroad -d allroad -tAc \
    "SELECT count(*) FROM scheduled_tasks WHERE enabled AND next_run_at IS NOT NULL AND next_run_at < now() - interval '10 minutes'" \
    2>/dev/null | tr -d '[:space:]' || true)"
  if [ -n "$overdue" ] && [ "$overdue" -gt 0 ] 2>/dev/null; then
    add_warn "scheduler: ${overdue} 个定时任务超过 10 分钟未触发"
  else
    NOTES+=("overdue_tasks=${overdue:-0}")
  fi
fi

# ---------- 汇总 ----------
if [ "${#FAILS[@]}" -gt 0 ]; then
  STATUS="FAIL"
  RC=1
elif [ "${#WARNS[@]}" -gt 0 ]; then
  STATUS="WARN"
  RC=0
else
  STATUS="OK"
  RC=0
fi
TS="$(date -Is)"
SUMMARY="${TS} [${STATUS}] ok=${#NOTES[@]} warn=${#WARNS[@]} fail=${#FAILS[@]}"

# 输出到 stdout（journald 可查）并追加到日志文件
emit() {
  printf '%s\n' "$1"
}
write_log() {
  local line="$1"
  if mkdir -p "$(dirname "$LOG_FILE")" 2>/dev/null; then
    printf '%s\n' "$line" >> "$LOG_FILE" 2>/dev/null || true
  fi
}
emit "$SUMMARY"
write_log "$SUMMARY"
for msg in "${FAILS[@]}"; do
  emit "  [FAIL] $msg"
  write_log "  [FAIL] $msg"
done
for msg in "${WARNS[@]}"; do
  emit "  [WARN] $msg"
  write_log "  [WARN] $msg"
done
for msg in "${NOTES[@]}"; do
  write_log "  [OK] $msg"
done
if [ "${#NOTES[@]}" -gt 0 ]; then
  emit "  [OK] ${NOTES[*]}"
fi

# 日志过大时截断保留最近 500 行
if [ -f "$LOG_FILE" ] && [ "$(stat -c %s "$LOG_FILE" 2>/dev/null || echo 0)" -gt 1048576 ]; then
  tail -n 500 "$LOG_FILE" > "${LOG_FILE}.tmp" 2>/dev/null && mv "${LOG_FILE}.tmp" "$LOG_FILE" || true
fi

# ---------- Webhook 告警（状态变化或持续异常每小时提醒一次） ----------
mkdir -p "$STATE_DIR" 2>/dev/null || true
prev_status=""
last_alert=0
if [ -f "$STATE_FILE" ]; then
  prev_status="$(grep -o '"last_status":"[^"]*"' "$STATE_FILE" 2>/dev/null | head -1 | cut -d'"' -f4 || true)"
  last_alert="$(grep -o '"last_alert":[0-9]*' "$STATE_FILE" 2>/dev/null | head -1 | cut -d: -f2 || true)"
  last_alert="${last_alert:-0}"
fi
NOW_TS="$(date +%s)"
should_alert=0
if [ -n "$ALERT_WEBHOOK_URL" ] && [ "$STATUS" != "OK" ]; then
  if [ "$STATUS" != "$prev_status" ] || [ $(( NOW_TS - last_alert )) -ge 3600 ]; then
    should_alert=1
  fi
fi
if [ "$should_alert" = "1" ]; then
  msg="[AllRoad 巡检 ${STATUS}] $(hostname) ${TS}"
  for m in "${FAILS[@]}"; do msg="${msg}"$'\n'"FAIL: ${m}"; done
  for m in "${WARNS[@]}"; do msg="${msg}"$'\n'"WARN: ${m}"; done
  json_str="$(python3 -c 'import json,sys; print(json.dumps(sys.argv[1], ensure_ascii=False))' "$msg" 2>/dev/null || printf '"%s"' "$(printf '%s' "$msg" | tr '\n' ' ' | sed 's/\\/\\\\/g; s/"/\\"/g')")"
  case "$ALERT_WEBHOOK_TYPE" in
    feishu) payload="{\"msg_type\":\"text\",\"content\":{\"text\":${json_str}}}" ;;
    generic) payload="{\"text\":${json_str},\"source\":\"allroad-healthcheck\"}" ;;
    dingtalk|wecom|*) payload="{\"msgtype\":\"text\",\"text\":{\"content\":${json_str}}}" ;;
  esac
  if curl -sf --max-time 8 -H 'Content-Type: application/json' -d "$payload" "$ALERT_WEBHOOK_URL" >/dev/null 2>&1; then
    last_alert="$NOW_TS"
    emit "  [ALERT] 已发送 Webhook 告警（${ALERT_WEBHOOK_TYPE}）"
  else
    emit "  [ALERT] Webhook 发送失败"
  fi
fi
if [ -n "$STATE_DIR" ]; then
  printf '{"last_status":"%s","last_alert":%s,"updated_at":"%s"}\n' "$STATUS" "${last_alert:-0}" "$TS" > "$STATE_FILE" 2>/dev/null || true
fi

exit "$RC"
