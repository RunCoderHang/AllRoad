# AllRoad · 全域通途

> 单人自托管、多端一体的多智能体个人 AI 助手 —— *Every road leads to your agent.*

- 产品/技术方案：[`AllRoad-产品与技术方案.md`](AllRoad-产品与技术方案.md)
- 设计契约：[`contracts/schema.sql`](contracts/schema.sql) · [`contracts/openapi.yaml`](contracts/openapi.yaml) · [`contracts/events.schema.json`](contracts/events.schema.json)
- 设计说明：[`docs/DESIGN-数据模型与接口契约.md`](docs/DESIGN-数据模型与接口契约.md) · [`docs/M1-任务拆解.md`](docs/M1-任务拆解.md)
- 环境准备：[`docs/ENV-SETUP.md`](docs/ENV-SETUP.md)（中枢 Linux 2C2G 走 01 分册 §9 低配模式）
- UI 原型：[`docs/design/prototype-v12.html`](docs/design/prototype-v12.html)

## 目录

```
contracts/   DDL / OpenAPI / 事件 Schema（契约先行）
backend/     FastAPI 中枢：app/、migrations/、tests/
deploy/      服务器端脚本：A 装依赖+自检、B 迁移、C Epic C 冒烟验收
docs/        方案、任务拆解、环境分册、原型
```

## 后端本地运行（需 Python ≥ 3.11）

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt        # 运行依赖 + 测试/lint 工具
cp .env.example .env                        # 按需填写 DATABASE_URL / REDIS_URL / 密钥
alembic upgrade head                        # 建表 + RLS（0001~0003）
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- 健康检查：`GET /healthz` → `{"db":"ok","redis":"ok"}`
- 首次初始化：`POST /v1/auth/bootstrap {"username","password"}`（仅首次成功，之后 409 `CONFLICT`）
- 登录：`POST /v1/auth/login {"username","password","remember_me","device_name","platform"}`
- 接口契约见 `contracts/openapi.yaml`；错误统一为 `Error{code,message,details}`。

## 测试与检查

```bash
cd backend
pytest            # 单元测试（不依赖真实 DB/Redis）
ruff check .      # 代码风格
mypy              # 类型检查
```

## 服务器端执行（git pull 后）

```bash
DB_PASSWORD='***' bash deploy/sprint1-A-setup.sh   # venv + 依赖 + .env + /healthz 自检
bash deploy/sprint1-B-migrate.sh                   # alembic upgrade head + 校验表/RLS（幂等，可重复执行）
SMOKE_USER=allroad SMOKE_PASS='***' bash deploy/sprint1-C-verify.sh   # Epic C 冒烟验收（认证/设备）
SMOKE_USER=allroad SMOKE_PASS='***' bash deploy/sprint1-D-verify.sh   # Epic D 冒烟验收（会话/消息/幂等/Outbox）
SMOKE_USER=allroad SMOKE_PASS='***' bash deploy/sprint1-E-verify.sh   # Epic E 冒烟验收（真实模型对话/WS 流式/usage）
SMOKE_USER=allroad SMOKE_PASS='***' bash deploy/sprint1-F-verify.sh   # Epic F 冒烟验收（Outbox Relay/presence/事件）
```

## 常驻服务（systemd）

`deploy/allroad-api.service`：单 worker uvicorn（127.0.0.1:8000）、`MemoryMax=512M`、`CPUQuota=100%`、`Restart=always`、日志追加 `/var/log/allroad-api.log`。

```bash
cp deploy/allroad-api.service /etc/systemd/system/allroad-api.service
systemctl daemon-reload && systemctl enable --now allroad-api
systemctl status allroad-api
# 更新代码后重启：git pull && systemctl restart allroad-api
```

> 注意：启用常驻服务后端口 8000 被占用，`sprint1-*-verify.sh` 会临时起 uvicorn 冲突；跑验收前先 `systemctl stop allroad-api`，或改脚本端口。

## 已实现接口（v0.7 契约的子集）

- Auth：`POST /v1/auth/bootstrap`、`/bootstrap-status`、`/login`、`/refresh`、`GET /v1/me`、`PUT /v1/me/password`
- Devices：`GET /v1/devices`、`DELETE /v1/devices/{device_id}`
- Conversations：`GET/POST /v1/conversations`、`GET/PATCH /v1/conversations/{id}`（游标分页 `(updated_at,id)` keyset）
- Messages：`GET /v1/conversations/{id}/messages?after_seq=&limit=`、`POST /v1/conversations/{id}/messages`（`Idempotency-Key` 幂等 24h；同事务写 `event_log` Outbox；后台触发 Agent 回合）
- Agent：`POST` 消息后后台执行 LangGraph 最小图（组装上下文 → OpenAI 兼容流式 → 落库 assistant 消息 + `usage_records` + `message.created` 事件）
- 实时：`WS /v1/stream?token=<access_token>&cursor=<last_seen_seq>`（`event_log` 回放 + Redis Pub/Sub 广播 + 心跳）
  - 持久事件 `message.created` / `conversation.updated` 带用户内 seq；瞬态 `message.delta` / `agent.status` / `device.presence` 信封 seq=0、不参与回放
  - Outbox Relay 后台每 1s 轮询 `event_log.delivered_at IS NULL`（宽限 1s）兜底重投；直发成功即回填 `delivered_at`
  - 设备在线状态：access token 携带 `did`，WS 连接期间 Redis `allroad:presence:{uid}:{did}` TTL 90s（心跳续期），上下线/远程吊销广播 `device.presence`

## 系统默认模型（Epic G 多模型 CRUD 之前的最小接入）

`backend/.env` 配置：

```dotenv
LLM_BASE_URL=https://api.example.com
LLM_API_KEY=sk-***
LLM_MODEL=your-model
LLM_TIMEOUT_SECONDS=60
```

未配置时对话仍会落库用户消息，但 Agent 回合会推送 `agent.status(error, detail=MODEL_NOT_AVAILABLE)`，不会写入 assistant 消息。

## 迁移记录

| 迁移 | 内容 |
| --- | --- |
| `0001_initial_schema` | 按 `contracts/schema.sql` 建 20 业务表 / 2 物化视图 / RLS |
| `0002_single_user_guards` | `uq_single_user` 唯一索引、`knowledge_retrievals` RLS（幂等） |
| `0003_session_revocation_ttl` | `sessions.revoked_reason` + `ttl_days`（区分吊销原因、继承刷新 TTL） |
