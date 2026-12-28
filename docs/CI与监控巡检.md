# CI 与监控巡检（M7）

## 1. 持续集成（GitHub Actions）

工作流：`.github/workflows/ci.yml`，触发条件：push 到 `main`、PR、手动 `workflow_dispatch`。

| Job | 运行内容 |
|---|---|
| `backend` | Python 3.12：`pip install -r requirements-dev.txt` → `ruff check app tests scripts` → `mypy app` → `pytest -q` |
| `web` | Node 20：`npm ci` → `npm run typecheck` → `npm run build`（静态导出） |
| `cli` | Node 20：`node --test`（apps/cli） |

本地复现同一门禁：

```bash
bash deploy/ci-check.sh          # 后端 ruff/mypy/pytest + CLI 测试 + Web typecheck
bash deploy/ci-check.sh --full   # 额外执行 Web 生产构建
```

> 缺少依赖时（如服务器未安装 `apps/web/node_modules`）Web 步骤会明确提示跳过；CI 中由独立 `web` job 保证执行。

## 2. 健康巡检（服务器端定时任务）

脚本：`deploy/healthcheck.sh`，systemd 单元：`deploy/allroad-healthcheck.service` + `.timer`（每 15 分钟，`OnCalendar=*:0/15`，含 0~30 秒随机延迟）。

### 检查项

| 检查 | 判定 |
|---|---|
| systemd 服务 | `allroad-api`、`nginx`、`allroad-backup.timer` 必须 active，否则 FAIL |
| API 健康 | `GET /healthz` 返回 `db=ok` 且 `redis=ok`，否则 FAIL |
| HTTPS 站点 | `https://127.0.0.1/` 返回 200，否则 FAIL |
| 前端产物 | `apps/web/out/index.html` 存在，否则 FAIL |
| 数据库备份 | 最新 `allroad-*.dump` 距今不超过 `BACKUP_MAX_AGE_HOURS`（默认 30h），否则 FAIL |
| 磁盘 / 内存 | `/` 使用率 ≥ `DISK_WARN_PCT`（85%）或可用内存 < 10% → WARN |
| 证书到期 | `aishawn.cn` 证书在 `CERT_WARN_DAYS`（14 天）内到期 → WARN |
| ERROR 日志 | 最近一小时 `ERROR` 日志 ≥ `LOG_ERROR_THRESHOLD`（20 条）→ WARN |
| 定时任务积压 | 启用且 `next_run_at` 超过 10 分钟未触发的任务数 > 0 → WARN |

- 退出码：`0` = OK/WARN，`1` = FAIL（systemd 会把 unit 标记为 failed，`systemctl --failed` 可见）。
- 报告追加到 `/var/log/allroad-health.log`（超过 1MB 自动截断保留最近 500 行），同时输出到 journald：`journalctl -u allroad-healthcheck.service`。
- 状态文件 `/var/lib/allroad-health/state.json` 记录最近状态与告警时间。

### 手动执行与排查

```bash
# 手动巡检
/data/opencode-workspace/AllRoad/deploy/healthcheck.sh

# 查看最近报告与定时器
tail -n 30 /var/log/allroad-health.log
systemctl list-timers allroad-healthcheck.timer
journalctl -u allroad-healthcheck.service -n 50 --no-pager

# 模拟失败（临时把 API 指向不可达端口，不写正式状态）
API_URL=http://127.0.0.1:1 RUN_SYSTEMD_CHECKS=0 STATE_DIR=/tmp/ht LOG_FILE=/tmp/ht.log \
  /data/opencode-workspace/AllRoad/deploy/healthcheck.sh; echo $?
```

### Webhook 告警配置

编辑 `/etc/allroad/health.env`（权限 600，已被 service 通过 `EnvironmentFile=-` 加载）：

```ini
ALERT_WEBHOOK_URL=https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=xxx
ALERT_WEBHOOK_TYPE=wecom      # wecom | dingtalk | feishu | generic
# 可选阈值覆盖
DISK_WARN_PCT=85
BACKUP_MAX_AGE_HOURS=30
CERT_WARN_DAYS=14
LOG_ERROR_THRESHOLD=20
```

- 仅在状态为 WARN/FAIL 时发送；**状态变化立即发送**，持续异常每小时最多提醒一次（避免刷屏）。
- 修改后无需重启定时器，下次巡检生效；可手动执行脚本立即验证。

### 安装 / 升级巡检单元（新服务器）

```bash
cp deploy/allroad-healthcheck.service deploy/allroad-healthcheck.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now allroad-healthcheck.timer
```

## 3. 相关运维文档

- 数据库备份、恢复、TOTP 锁定自救、回归评测：见 [`备份与恢复.md`](备份与恢复.md)。
- 日志中的 `X-Request-ID` 可用于把前端错误提示定位到具体请求日志。
