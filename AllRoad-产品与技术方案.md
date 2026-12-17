# AllRoad · 产品与技术方案（PRD + 技术设计）

> 文档版本：v0.6（单人自托管）
> 更新日期：2026-12-13
> 状态：需求/原型/契约已统一为「单人自托管」；代码待 Epic B 服务器执行后恢复
> 一句话：**AllRoad —— 一个跑在 Linux 中枢上、从 Web / CLI / iPhone / Mac(PWA) 任意入口接入、共享同一份记忆与上下文的多智能体个人 AI 助手（单人自托管）。**
>
> **版本变更摘要**
> - v0.2~v0.5：多端同步、外置知识库、多模型、初期多用户 RBAC 等（历史）。
> - **v0.6（当前，2026-12-13）**：**从「多用户团队 RBAC（~100 人）」转向「单人自托管」**——去掉管理员/成员角色、邀请、审计；保留用户名+密码登录；新增**首次安装初始化**（bootstrap）设置唯一账号；智能体/技能可见性简化为私有；知识库连接器与用量统计并入个人设置；保留「快速搜索（前端本地搜索）」。

---

## 1. 产品概述

### 1.1 定位

**AllRoad** 是一个**单人自托管、多端一体**的多智能体 AI 助手：
- **单账号**：系统内只有一个用户（由首次初始化创建），有用户名+密码登录，无角色/无团队/无邀请。
- **多端**：Web、CLI、iPhone、Mac(Web/PWA)，共享同一账号与同一份会话/记忆，实时同步。
- **多智能体**：用户可创建多个智能体（人设/示例/工具/技能/知识库/模型），自由切换、管理。

### 1.2 核心理念

- **One Agent, Every Road**：中枢为唯一事实源，多端只是入口。
- **数据自掌控**：自托管，模型密钥/对话/记忆都在自己服务器；模型调用在服务器侧。
- **可插拔**：模型、知识库（外接）、工具可插拔。

---

## 2. 品牌与命名

- **英文名**：AllRoad；**中文名**：全域通途
- **Slogan**：*Every road leads to your agent.* / 「条条大路，皆通你的智能体。」
- **视觉基调**：冷色科技蓝 + 中性灰，深/浅双主题。

---

## 3. 目标用户与场景

- **目标用户**：个人用户 / 开发者，希望拥有一个自托管、跨设备统一、可自配模型与知识库的私人 AI 助手。
- **核心场景**：跨端接续（手机聊→电脑续）、终端自动化（CLI 跑命令）、长任务托管、统一记忆、个人知识库问答、多模型协同、多智能体分工。

---

## 4. 核心功能

### 4.1 功能清单

| 模块 | 功能 |
| --- | --- |
| 账号与登录 | **用户名+密码登录**（Argon2 + JWT）；**首次安装初始化**设置唯一账号；**自助修改密码**；设备管理/远程登出 |
| 多智能体 | 创建/编辑/删除/切换；人设（系统提示词/语气/开场白）、**结构化示例**、**工具白名单**、技能、知识库、默认模型与参数 |
| 技能（Skill） | 独立可复用资源（提示词+工具+知识库+模型），被智能体选择 |
| 对话 | 多会话、流式输出、Markdown、来源引用、重新生成、引用回复；**对话为主 + 侧边历史会话** |
| Agent | 自研 LangGraph 编排 + 可插拔工具（MCP）|
| 多模型 | 自行添加多 provider/模型，切换，按功能绑定（对话/摘要/记忆抽取/Embedding）+ fallback |
| 知识库（外接） | 自行配置 **RAGFlow** 连接器（endpoint 可空预留、密钥加密不回显）|
| 记忆 | 会话记忆 + 长期记忆（向量）|
| 多端同步 | WebSocket 事件 + Outbox + 断线游标回放 |
| 快速搜索 | 侧栏 ⌘K，**前端本地搜索**智能体/会话/技能 |
| 用量统计 | 个人设置内查看请求/tokens/成本 |

### 4.2 非目标

- 多用户/角色权限（RBAC）、邀请、团队共享、系统级管理后台、审计（单人场景不做）
- 平台内自建 RAG 引擎（改为外接）
- Mac 原生 App（Web/PWA 覆盖）；多租户 SaaS

---

## 5. 总体架构

### 5.1 分层

```
客户端（瘦客户端）Web(Next.js，含 Mac PWA) / CLI(Node/TS) / iPhone(SwiftUI)
        │ HTTPS(REST) + WSS
网关层 FastAPI（无状态多副本）· 认证(用户名/JWT) · 限流 · WebSocket Hub · Redis Pub/Sub
        │
Agent 核心（Python，中枢单内核）LangGraph 编排 · 多智能体/技能 · Model Router · Tool/MCP · 外置知识库连接器 · 记忆 · Checkpoint
        │（模型调用在服务器侧）
数据层 PostgreSQL(业务+事件日志+向量) · Redis(缓存/队列/PubSub) · MinIO · 外部 LLM/RAGFlow
```

### 5.2 原则
- 单一事实源（PostgreSQL）；数据按 `owner_user_id/user_id` 归属（**保留 RLS 兜底**，单账号下即本人）。
- 中枢单内核 + 全瘦客户端；契约先行（OpenAPI/JSON Schema）。
- 事件驱动 + Outbox；Agent 可中断恢复（checkpoint）。

### 5.3 容量
- 单人自托管：**单机 2C2G（Ubuntu24）低配即可**（见 `docs/environments/01-中枢服务器-Linux.md` §9：swap 2G、限内存/CPU、单 worker、RAGFlow 外置、模型走云端）。无需多用户并发治理。

---

## 6. 技术选型

| 层 | 技术 |
| --- | --- |
| 后端 / Agent | Python(FastAPI + LangGraph)；自研编排 + 可插拔工具（MCP，开源 agent 作工具接入） |
| 数据 / 同步 | PostgreSQL16 + pgvector、Redis、Outbox + WebSocket + 游标回放、RLS、Alembic |
| Web / Mac | TypeScript + Next.js（PWA 覆盖 Mac） |
| CLI | Node/TS + oclif |
| iPhone | SwiftUI（仅 iPhone；Mac 用 Web/PWA） |
| 契约 | OpenAPI 3.1 + JSON Schema；生成 TS/Swift SDK |
| 部署 | Docker/Compose → K8s；Nginx/Caddy |

---

## 7. 多端设计

- **Web**：登录（用户名/密码 + 首次初始化入口）；智能体中心（我的智能体、收藏、本地搜索）；对话为主 + 左侧历史会话（按智能体分组可折叠）；技能/知识库/模型/设备与同步/个人设置（含知识库连接器、用量统计）；快速搜索 ⌘K；深/浅主题。
- **iPhone**：对话为主；历史会话置**左侧滑出抽屉**；顶部切换智能体；语音/推送。
- **Mac**：Web/PWA。
- **CLI**：`allroad login`、`agent list/use/create`、`chat`、`/task`、`/sync pull|status`、`/skill list`。

---

## 8. 多端信息同步

- 中枢唯一事实源；写操作落库 + 同事务写 `event_log`（Outbox）→ Redis Pub/Sub → WS 广播。
- 事件：`message.created/delta`、`agent.status`、`conversation.updated`、`memory.updated`、`device.presence`、`task.progress`、`kb.updated`。
- 断线增量回放：`last_seen_seq` + cursor。单账号下"多端同步"指本人多设备，天然一处数据源。

---

## 9. Agent 核心

- **编排**：LangGraph（意图→规划→工具→生成→记忆），checkpoint 持久化。
- **多智能体**：agents 表（owner 本人）；配置人设/示例/工具白名单/技能/知识库/默认模型/参数。
- **技能 Skill**：独立资源，被智能体选择；提示词+工具+知识库+模型。
- **多模型**：provider/model/binding 均归属本人；按功能绑定 + fallback。
- **知识库外接**：Knowledge Connector（首个 RagflowAdapter）；endpoint 可空预留、密钥加密。
- **工具**：内置（搜索/代码执行/知识库检索/HTTP/文件/时间日历）+ MCP 外部工具；高危沙箱。
- **记忆**：短期上下文 + 长期向量。

---

## 10. 数据模型（v0.7 · 单用户，详见 contracts/schema.sql）

20 张业务表：`users`(username,无 role/email)、`devices`、`sessions`、`model_providers`、`models`、`model_bindings`、`agents`(无 visibility)、`skills`(无 visibility)、`agent_skills`、`user_agent_favorites`、`conversations`、`messages`(含 metadata)、`event_log`、`tasks`、`tool_runs`、`memories`、`knowledge_connectors`(owner_user_id)、`knowledge_retrievals`、`idempotency_keys`、`usage_records` + 物化视图 2 个。
**已删除**：`invitations`、`audit_logs`；枚举 `user_role/connector_visibility/visibility_scope`。
RLS：按 `user_id/owner_user_id = app.user_id` 过滤（19 条策略）。

---

## 11. API 契约（v0.7，详见 contracts/openapi.yaml）

- **Auth**：`POST /v1/auth/login`（username+password+remember_me）、`POST /v1/auth/refresh`、`GET /v1/auth/bootstrap-status`、`POST /v1/auth/bootstrap`（首次初始化唯一账号，之后关闭）。
- **Me**：`GET /v1/me`、`PUT /v1/me/password`（自助改密）。
- **Devices/Agents/Skills**：CRUD（本人）。
- **Conversations/Messages**：会话、消息、regenerate、reply_to、幂等。
- **Providers/Models/ModelBindings**：本人多模型。
- **Knowledge**：`GET /v1/knowledge-bases`、`POST /v1/knowledge/retrieve`、`/v1/knowledge-connectors`（本人 CRUD + test）。
- **Tasks**：`/v1/tasks` 列表/详情/取消。**Usage**：`GET /v1/usage`。
- **已删除**：`/v1/auth/register`、全部 `/v1/admin/*`。

---

## 12. 部署

- 单人：单机 2C2G 低配（§5.3 / 环境文档 §9）。
- 可观测：Prometheus/Grafana/Loki（可选）。

---

## 13. 安全

- **登录**：用户名+密码（Argon2）+ JWT（access 短效 + refresh 轮换 + remember_me 控制 TTL）；首次初始化后才可登录。
- **访问控制**：单账号；数据按 owner 过滤 + RLS 兜底；**无角色区分**（无 require_admin/管理后台）。
- **Web 防护**：TLS、注入（ORM 参数化/最小权限）、XSS/CSRF（CSP/Markdown sanitize）、限流、日志脱敏、密钥加密不回显。
- **工具执行**：沙箱 + 资源限制。

---

## 14. 目录结构（Monorepo）

`contracts/`(schema.sql/openapi/events) · `backend/`(app/agent/models/migrations) · `apps/`(web/cli/ios) · `packages/`(api-client-ts/swift) · `deploy/` · `docs/`。

---

## 15. 里程碑

| 里程碑 | 目标 |
| --- | --- |
| M1 中枢 MVP | FastAPI + LangGraph + **用户名登录 + 首次初始化** + 多智能体 + 多模型 + 会话/消息 + 同步 |
| M2 Web | Next.js（智能体/对话为主+侧栏历史/设置/快速搜索） |
| M3 同步 | WS + Outbox + 回放 |
| M4 CLI | oclif |
| M5 iPhone | SwiftUI（Mac 用 PWA） |
| M6 工具/知识库/Skill | MCP + RAGFlow 连接器 + Skill |
| M7 生产化 | 安全/可观测/部署 |

---

## 16. 风险

- 单机资源（2C2G）→ 低配模式；上游模型限流→队列/多 key；契约漂移→契约先行+SDK 生成；外置知识库稳定性→健康检查降级。

---

## 17. 已确认决策（D 系列）

| 项 | 决策 |
| --- | --- |
| **D24 单用户（2026-12-13）** | 单人自托管；删 role/invitations/audit_logs；保留用户名+密码；**首次初始化**创建唯一账号；删 `/v1/admin/*`、`/v1/auth/register`；visibility 私有；连接器/用量并入设置；快速搜索=前端本地搜索 |
| D17 Agent 内核 | 自研 LangGraph + 可插拔工具（MCP） |
| D18 Skill | 纳入（独立资源） |
| D21 多智能体 | 一等公民 |
| D22 Mac | Web/PWA（SwiftUI 仅 iPhone） |
| D23 | 砍会话级知识库/Skill（只绑智能体级） |
| 技术栈 | Python/TS/SwiftUI；PG16+pgvector+Redis+Outbox+WS+RLS+Alembic |
| 知识库 | 外接 RAGFlow（个人配置） |
| 模型 | OpenAI 兼容、按功能绑定 |
| 交付 | 本地生成文件 → git push → 服务器 pull 执行 |

> 已废弃（历史）：D3「~100 人团队 + 管理员/成员 RBAC」。