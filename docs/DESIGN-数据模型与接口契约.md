# AllRoad · 细化设计：数据模型与接口契约

> 版本：v0.5（与主方案 AllRoad-产品与技术方案.md v0.5 对齐）
> 日期：2026-12-08
> 性质：**设计契约文档**。含 DDL / OpenAPI / 事件 Schema，用于评审与后续迁移、SDK 生成；**不含业务实现代码**。
> **v0.5 变更**：新增多智能体三表（`agents` / `skills` / `agent_skills`）与 Agents / Skills 接口域；`conversations` 增加 `agent_id`；`agents/skills` 采用**读写分离 RLS**（team/system 可读、owner 可写）。

---

## 0. 本文件包

| 文件 | 作用 |
| --- | --- |
| `docs/DESIGN-数据模型与接口契约.md` | 本文（设计说明） |
| `contracts/schema.sql` | PostgreSQL 数据模型 DDL（含枚举、索引、RLS） |
| `contracts/openapi.yaml` | REST 接口契约（OpenAPI 3.1 骨架） |
| `contracts/events.schema.json` | 实时事件契约（JSON Schema 2020-12） |

---

## 1. 设计目标与边界

- **单一事实源**：所有权威数据在中枢 PostgreSQL。
- **多用户隔离**：`user_id` 维度 + 行级安全（RLS）兜底。
- **契约先行**：OpenAPI / JSON Schema 为唯一契约，生成 TS / Swift SDK。
- **可追溯、可扩展**：UUID 主键、事件日志（Outbox）、按域拆分接口与角色。

> 边界：本文只定义「存什么、怎么暴露」，不定义业务算法（Agent 编排、检索逻辑等）。

---

## 2. 数据模型

### 2.1 设计约定

| 约定 | 说明 |
| --- | --- |
| 主键 | 统一 `uuid`（`gen_random_uuid()`），避免自增泄露规模、便于分布式生成 |
| 时间 | 统一 `timestamptz`（UTC 存储） |
| 邮箱 | `citext`（大小写不敏感） |
| 序号 | `event_log.seq` 为用户内全局递增；`messages.seq` 为会话内递增 |
| 加密字段 | `*_enc`（模型密钥、连接器密钥）由应用层/KMS 加密后存储，永不回显明文 |
| 逻辑状态 | `enabled/revoked/status` 表达状态；软删除按需再加 `deleted_at` |
| 审计 | 管理员关键操作写 `audit_logs` |

### 2.2 ER 关系（简）

```
users 1 ──< devices
users 1 ──< sessions
users 1 ──< agents（多智能体，visibility：private/team/system）
users 1 ──< skills（技能包，独立资源）
agents N ──< agent_skills >── N skills（关联表）
users 1 ──< conversations >── agents（conversations.agent_id，可空=通用）
conversations 1 ──< messages
users 1 ──< event_log
users 1 ──< tasks
users 1 ──< memories
users 1 ──< model_providers 1 ──< models 1 ──< model_bindings >── users
users(admin) 1 ──< knowledge_connectors（系统级，visibility 控制可见）
users 1 ──< knowledge_retrievals >── knowledge_connectors
users 1 ──< invitations / audit_logs
messages 1 ──< tool_runs
conversations 1 ──< tasks
```

### 2.3 表一览

| 表 | 用途 | 关键点 |
| --- | --- | --- |
| `users` | 账号 + 角色 | `role(admin/member)`、`event_seq` 事件序号游标 |
| `invitations` | 管理员邀请成员 | 一次性 token（哈希存）、过期时间 |
| `audit_logs` | 审计 | 操作者/动作/目标/IP |
| `devices` | 设备 | 平台枚举、可吊销 |
| `sessions` | 登录会话 | refresh token 哈希、过期 |
| **`agents`** | **智能体（一等公民）** | owner 自建（private/team）或管理员发布（system）；人设/示例/工具白名单/知识库/默认模型/参数；`examples` 为结构化 few-shot 数组 |
| **`skills`** | **技能包（独立可复用）** | 提示词+工具+知识库+可选模型（NULL=继承智能体）；visibility 同 agents |
| **`agent_skills`** | 智能体↔技能关联 | 联合主键；可见性跟随所挂智能体（EXISTS 策略） |
| `conversations` | 会话 | **`agent_id` 归属智能体（可空=通用）**；可挂 `model_id`（会话级模型覆盖） |
| `messages` | 消息 | 会话内 `seq` 唯一、`user_id` 冗余利于 RLS |
| `event_log` | 事件日志/Outbox | 用户内 `seq` 唯一、`delivered_at` 待投递 |
| `tasks` | 长任务 | 状态/进度/结果 |
| `tool_runs` | 工具调用 | 参数/结果/状态，关联消息 |
| `memories` | 长期记忆 | `vector(1536)` + HNSW 索引 |
| `model_providers` | 模型供应商 | **每用户** `owner_user_id`、密钥加密 |
| `models` | 模型 | 能力标签数组、上下文长度、价格 |
| `model_bindings` | 功能→模型绑定 | `purpose` 唯一（每用户每用途） |
| `knowledge_connectors` | 外置知识库连接器 | **系统级**、`created_by` 管理员、`endpoint` 可空预留 |
| `knowledge_retrievals` | 检索日志（可选） | 便于审计/排障 |
| `idempotency_keys` | 幂等键 | `(user_id,key)` 主键、24h 过期 |
| `usage_records` | 用量明细 | token/成本，支撑看板物化视图 |

### 2.4 序号分配机制

- **事件序号 `event_log.seq`**（用户内全局）：
  在写事件的事务内执行 `UPDATE users SET event_seq = event_seq + 1 WHERE id = :uid RETURNING event_seq;`，用返回值作为 `seq`。保证同用户事件严格全序。
- **消息序号 `messages.seq`**（会话内）：
  事务内对目标会话取当前最大 `seq + 1`（或维护 `conversations.msg_seq` 计数器后自增），配合 `UNIQUE(conversation_id, seq)` 防重。
- **客户端回放**：客户端保存 `last_seen_seq`，重连带 `cursor`，服务端返回 `seq > cursor` 的事件。

### 2.5 行级安全（RLS）

- 事务开始执行 `SET LOCAL app.user_id = '<uuid>'`。
- 策略统一为 `user_id = current_setting('app.user_id', true)::uuid`（模型表用 `owner_user_id`）。
- 未设置时 `current_setting` 返回 NULL，比较不命中 → **默认拒绝**，避免越权读取。
- 管理接口（用户/邀请/审计/连接器）使用受控高权限连接；**默认不允许跨用户读取 messages / memories**（隐私）。

### 2.6 分区与归档

- `event_log` 生产环境建议**按月或 user_id 哈希分区**，并设保留窗口（30/90 天），冷数据归档对象存储。
- `messages` 长期量大时可按会话/时间分区。
- 流式 `message.delta` **不落库**（只落最终 `message.created`），降低写入压力。

---

## 3. API 契约

### 3.1 通用约定

| 项 | 约定 |
| --- | --- |
| 版本 | 路径前缀 `/v1` |
| 鉴权 | `Authorization: Bearer <access_token>`（JWT） |
| 时间 | ISO-8601（UTC） |
| 分页 | 游标分页：请求 `cursor` + `limit`，响应 `next_cursor` |
| 错误 | 统一 `Error{ code, message, details? }` |
| 幂等 | 发送消息支持 `Idempotency-Key`（防重复提交，后续补充） |
| 限流 | 触发时返回 `429`，建议带 `Retry-After` |
| 流式 | REST 返回 `202`，增量经 WebSocket 推送 |

### 3.2 接口清单（按域）

| 域 | 接口 | 说明 | 权限 |
| --- | --- | --- | --- |
| Auth | `POST /v1/auth/login`、`POST /v1/auth/refresh` | 登录/刷新 | 公开 |
| Me | `GET /v1/me` | 当前用户与角色 | 登录 |
| Devices | `GET /v1/devices`、`DELETE /v1/devices/{id}` | 设备列表/远程登出 | 登录 |
| **Agents** | `GET/POST /v1/agents`、`GET/PATCH/DELETE /v1/agents/{id}` | **多智能体 CRUD**（列表含 private/team/system，可 `?scope=` 过滤） | 登录（写仅 owner） |
| **Skills** | `GET/POST /v1/skills`、`PATCH/DELETE /v1/skills/{id}` | **技能包 CRUD**（独立资源，被智能体选择复用） | 登录（写仅 owner） |
| Conversations | `GET/POST /v1/conversations`、`GET/PATCH /v1/conversations/{id}` | 会话 | 登录 |
| Messages | `GET/POST /v1/conversations/{id}/messages` | 历史/发送（流式走 WS） | 登录 |
| Providers | `GET/POST /v1/providers`、`PATCH/DELETE /v1/providers/{id}`、`POST .../test` | **自己的**供应商 | 登录 |
| Models | `GET/POST /v1/models`、`PATCH/DELETE /v1/models/{id}`、`GET /v1/models/available` | **自己的**模型 | 登录 |
| ModelBindings | `GET/PUT /v1/model-bindings` | 功能→模型绑定 | 登录 |
| Knowledge | `GET /v1/knowledge-bases`、`POST /v1/knowledge/retrieve` | 使用管理员开放的知识库 | 登录 |
| Admin-Users | `GET/POST /v1/admin/users`、`PATCH/DELETE /v1/admin/users/{id}` | 成员管理 | **admin** |
| Admin-Invitations | `GET/POST /v1/admin/invitations` | 邀请成员 | **admin** |
| Admin-Knowledge | `GET/POST/PATCH/DELETE /v1/admin/knowledge-connectors`、`.../{id}/test` | 连接器+密钥 | **admin** |
| Admin-Audit | `GET /v1/admin/audit-logs` | 审计查询 | **admin** |

> 权限落地：后端统一依赖 `require_user` / `require_admin`；前端隐藏仅作体验优化。

### 3.3 登录流程

```
POST /v1/auth/login {email, password}
        │  校验密码（Argon2）
        ▼
返回 {access_token(15m), refresh_token(长期), token_type, expires_in}
        │
后续请求：Authorization: Bearer <access_token>
        │
access 过期 → POST /v1/auth/refresh {refresh_token} → 新令牌对（轮换，旧 refresh 失效）
```

- 暂不接入第三方/OAuth（已确认）；后续上架若要第三方登录，再补 Sign in with Apple。

### 3.4 实时与流式（WebSocket）

- 端点：`wss://<host>/v1/stream?token=<access_token>&cursor=<last_seen_seq>`
- 客户端发：`{ "type": "ping" }`、`{ "type": "ack", "seq": n }`、`{ "type": "cancel", "conversation_id": "..." }`
- 服务端下发：严格遵循 `contracts/events.schema.json` 的信封与载荷。
- 流式生成：原消息经 `message.delta` 逐片推送，结束后发最终 `message.created`。

---

## 4. 事件契约

### 4.1 信封

```json
{
  "id": "uuid",
  "seq": 1024,
  "user_id": "uuid",
  "type": "message.created",
  "ts": "2026-11-30T10:00:00Z",
  "payload": { }
}
```

### 4.2 事件类型

| type | 关键载荷 | 用途 |
| --- | --- | --- |
| `message.created` | conversation_id, message | 新消息（含最终助手消息） |
| `message.delta` | conversation_id, message_id, delta, seq | 流式分片 |
| `agent.status` | conversation_id, status, tool_name? | 思考/调工具/完成/错误 |
| `conversation.updated` | conversation_id, patch | 标题/模型变更 |
| `memory.updated` | memory_id, kind, digest?, deleted? | 记忆变更 |
| `device.presence` | device_id, online, platform? | 设备在线状态 |
| `task.progress` | task_id, percent, status? | 长任务进度 |
| `kb.updated` | connector_id, enabled, name? | 管理员变更知识库 |

### 4.3 回放语义

- 每条事件带用户内单调 `seq`；客户端从 `last_seen_seq + 1` 起回放。
- 服务端保留窗口内的事件均可回放；超窗口需客户端做**全量重同步**（重新拉会话/消息快照）。
- `message.delta` 属于瞬时事件，可不参与长期回放（以最终 `message.created` 为准）。

---

## 5. 契约驱动（后续）

- CI 校验 `openapi.yaml` 与 `events.schema.json` 合法性。
- 由 OpenAPI 生成 `packages/api-client-ts`、`packages/api-client-swift`。
- 由 DDL 生成/校验 Alembic 迁移（人工评审后落库）。
- 物化视图 `mv_usage_daily` / `mv_usage_by_model` 由 Celery beat 定时 `REFRESH ... CONCURRENTLY`（见 6.5）。

---

## 6. 关键规则（已落地）

> 以下规则已写入 DDL / OpenAPI；RAGFlow 字段映射待部署后按真实响应校准（见 6.6）。

### 6.1 幂等（写操作去重）

- 客户端每次「发送消息」生成 **UUIDv4**，放请求头 `Idempotency-Key`。
- 服务端按 `(user_id, key)` 记录于 `idempotency_keys` 表，**窗口 24 小时**（`expires_at`）。
- 命中同键：返回首次的 `status_code + response`；若 `request_hash` 不一致 → `409 CONFLICT_IDEMPOTENCY`。
- 过期键由定时任务清理。

### 6.2 分页游标（opaque cursor）

- 采用 keyset 分页：会话按 `(updated_at desc, id desc)`、审计按 `(created_at desc, id desc)`；消息用 `after_seq`。
- `cursor = base64url(JSON{"k": 排序值, "i": id})`；响应 `next_cursor`，末页为 `null`。
- 可选 `HMAC-SHA256` 签名防伪造；隔离仍由服务端 `user_id` + RLS 保证。

### 6.3 RAGFlow 返回映射（适配层）

| 我方字段 | RAGFlow 侧（以部署版本为准） | 说明 |
| --- | --- | --- |
| 请求 `kb_ids` | `dataset_ids` | 知识库/数据集 |
| 请求 `query` | `question` | 查询 |
| `chunks[].content` | `chunk.content` | 片段正文 |
| `chunks[].score` | `chunk.similarity` | 相关性分数 |
| `chunks[].source` | `chunk.document_keyword` / `document_name` | 来源 |
| `chunks[].metadata` | `document_id`/`chunk_id`/`highlight` … | 原样携带 |
| 上游 `code != 0` | → `KB_UPSTREAM_ERROR` | 统一错误映射 |

- `knowledge_connectors.config` 存：`default_dataset_ids`、`top_k`、`similarity_threshold`、`timeout_ms`。
- 部署后用真实响应校准字段名（见 6.6）。

### 6.4 错误码字典

见 `openapi.yaml` 的 `Error.code` 枚举（18 个分域码）；错误响应 `details.request_id` 便于排障。

| code | HTTP | 含义 |
| --- | --- | --- |
| AUTH_INVALID_CREDENTIALS | 401 | 邮箱或密码错误 |
| AUTH_TOKEN_EXPIRED | 401 | access 过期（触发刷新） |
| AUTH_TOKEN_INVALID | 401 | token 非法 |
| AUTH_REFRESH_REUSED | 401 | 刷新令牌复用（按泄露处理） |
| FORBIDDEN_ROLE | 403 | 需要管理员 |
| RESOURCE_NOT_FOUND | 404 | 不存在/无权见 |
| VALIDATION_ERROR | 422 | 参数校验失败 |
| CONFLICT_IDEMPOTENCY | 409 | 幂等键冲突且请求体不同 |
| RATE_LIMITED | 429 | 触发限流 |
| PROVIDER_TEST_FAILED | 502 | 供应商连通性失败 |
| MODEL_NOT_AVAILABLE | 409 | 模型未启用/不可用 |
| MODEL_BINDING_INVALID | 422 | 功能绑定不合法 |
| KB_NOT_CONFIGURED | 409 | 连接器未配置 |
| KB_CONNECTOR_DISABLED | 409 | 连接器未启用 |
| KB_UPSTREAM_ERROR | 502 | 外部知识库调用失败 |
| CANCEL_NOT_ALLOWED | 409 | 当前任务不可取消 |
| INTERNAL_ERROR | 500 | 未预期错误 |
| SERVICE_UNAVAILABLE | 503 | 依赖不可用 |

### 6.5 用量与成本视图

- 明细：`usage_records`（每用户/模型/会话，含 prompt/completion tokens 与 cost）。
- 汇总物化视图：`mv_usage_daily`、`mv_usage_by_model`；Celery beat **每小时 `REFRESH MATERIALIZED VIEW CONCURRENTLY`**。
- 成本 = `prompt_tokens×price_in + completion_tokens×price_out`（价格在 `models` 表）。
- 权限：成员查自己的（RLS），管理员查全站汇总（物化视图不支持 RLS，应用层按 `user_id` 过滤）。

### 6.6 部署后仍需校准 / 后置项

1. RAGFlow 实际返回字段名（按版本）。
2. 物化视图刷新频率是否满足看板实时性。
3. **`agent.updated` / `skill.updated` 事件暂后置**（低频变更，前端刷新拉取即可；进入 events.schema.json 前需评估广播范围——team/system 资源跨用户可见，不能仅按 owner 频道广播）。
4. `agents.examples` 的运行时注入格式（few-shot 消息拼装规则）在 Agent 编排实现时细化。