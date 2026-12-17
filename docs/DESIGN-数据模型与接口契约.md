# AllRoad · 细化设计：数据模型与接口契约

> 版本：v0.7（单人自托管，2026-12-13）
> 性质：**设计契约文档**。含 DDL / OpenAPI / 事件 Schema，用于评审与迁移、SDK 生成；**不含业务实现代码**。
> v0.7 变更：**单用户化**——`users.username` 登录（无 role/email）；删 `invitations`/`audit_logs`；agents/skills 去 `visibility`；`knowledge_connectors.owner_user_id`；无 `/v1/admin/*` 与 `/v1/auth/register`；新增 `bootstrap`。

---

## 0. 本文件包
| 文件 | 作用 |
| --- | --- |
| `docs/DESIGN-数据模型与接口契约.md` | 本文（设计说明） |
| `contracts/schema.sql` | PostgreSQL DDL（v0.7，20 业务表） |
| `contracts/openapi.yaml` | REST 契约（v0.7，33 paths） |
| `contracts/events.schema.json` | 实时事件契约 |

---

## 1. 设计原则
- 单一事实源（PostgreSQL）；单账号，数据按 `user_id/owner_user_id` 归属，RLS 兜底。
- 契约先行（OpenAPI/JSON Schema），生成 TS/Swift SDK。
- 事件驱动（Outbox）+ 断线游标回放。
- 单用户：无角色、无邀请、无审计、无管理后台。

---

## 2. 数据模型

### 2.1 约定
| 约定 | 说明 |
| --- | --- |
| 主键 | `uuid`（gen_random_uuid） |
| 时间 | `timestamptz` |
| 登录 | `username`（citext，唯一）+ Argon2 |
| 单账号 | 系统仅一个 `users` 行（bootstrap 创建）；`CREATE UNIQUE INDEX uq_single_user ON users((true))` 兜底 |
| 序号 | `event_log.seq` 用户内全局递增；`messages.seq` 会话内递增 |
| 加密 | `*_enc`（模型/连接器密钥）加密存储，不回显 |

### 2.2 ER（简）
```
users 1 ──< devices / sessions
users 1 ──< model_providers 1 ──< models 1 ──< model_bindings
users 1 ──< agents N ──< agent_skills >── N skills
users 1 ──< user_agent_favorites >── agents
users 1 ──< knowledge_connectors 1 ──< knowledge_retrievals
users 1 ──< conversations 1 ──< messages
users 1 ──< event_log / tasks / tool_runs / memories / usage_records
```

### 2.3 表（20 业务表）
`users`(username, 无 role/email) · `devices` · `sessions` · `model_providers` · `models` · `model_bindings` · `agents`(无 visibility) · `skills`(无 visibility) · `agent_skills` · `user_agent_favorites` · `conversations`(agent_id) · `messages`(metadata) · `event_log` · `tasks` · `tool_runs` · `memories` · `knowledge_connectors`(owner_user_id) · `knowledge_retrievals` · `idempotency_keys` · `usage_records` + 物化视图 2 个。
> 已删除：`invitations`、`audit_logs`；枚举 `user_role/connector_visibility/visibility_scope`。

### 2.4 RLS
`SET LOCAL app.user_id`；策略统一 `user_id/owner_user_id = current_setting('app.user_id')`。**19 条策略**（含 agents/skills/agent_skills 的 owner 读、`knowledge_retrievals`；其中 0002 为老库补齐，schema.sql 同步已含）。

---

## 3. API（v0.7 概览）
- **Auth**：`POST /v1/auth/login`(username+password+remember_me)、`/refresh`、`GET /v1/auth/bootstrap-status`、`POST /v1/auth/bootstrap`(首次初始化唯一账号，之后 409 CONFLICT)。
- **Me**：`GET /v1/me`、`PUT /v1/me/password`（校验当前密码；**修改后吊销该用户全部会话，需重新登录**）。
- **Devices/Agents/Skills/Conversations/Messages/Providers/Models/ModelBindings/Tasks/Knowledge**：本人 CRUD/操作。
- **Usage**：`GET /v1/usage`。
- **已删除**：`/v1/admin/*`、`/v1/auth/register`。

错误码：统一 `Error{code,message,details}`；关键码 `AUTH_INVALID_CREDENTIALS/AUTH_TOKEN_EXPIRED/AUTH_TOKEN_INVALID/AUTH_REFRESH_REUSED/CONFLICT/VALIDATION_ERROR/RESOURCE_NOT_FOUND`。

---

## 4. 事件
`message.created/delta`、`agent.status`、`conversation.updated`、`memory.updated`、`device.presence`、`task.progress`、`kb.updated`；信封含 `seq`，客户端按 `last_seen_seq` 回放。
- 持久事件（写 `event_log`，如 `message.created`）带用户内全局 seq（≥1），可 `cursor` 回放；
- 瞬态事件（`message.delta` / `agent.status`）不落库、不参与回放，信封 `seq=0`；`message.delta.payload.seq` 为分片序号（从 1 递增）。

---

## 5. 迁移
- `0001_initial_schema`：读取 `contracts/schema.sql` 建全部对象。
- `0002_single_user_guards`（已落地）：`uq_single_user` 唯一索引、`knowledge_retrievals` RLS（幂等 DDL），修正 bootstrap 并发与缺 RLS。
- `0003_session_revocation_ttl`（已落地）：`sessions.revoked_reason`（rotated/device_revoked/password_changed/reuse_detected）与 `sessions.ttl_days`；仅 `rotated` 旧令牌触发复用检测全量吊销，轮换时 TTL 直接继承。
- **注意**：0001 依赖 `contracts/schema.sql`（仓库需包含 contracts/）；后续建议将 DDL 内联或随迁移分发以自包含。

---

## 6. 契约驱动
CI 校验 OpenAPI/事件 Schema；生成 `api-client-ts`/`api-client-swift`；DDL → Alembic 迁移人工评审。