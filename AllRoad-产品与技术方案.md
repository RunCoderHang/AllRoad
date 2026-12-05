# AllRoad · 产品与技术方案（PRD + 技术设计）

> 文档版本：v0.1（草案）
> 更新日期：2026-11-28
> 状态：需求与架构设计阶段（暂不进入编码）
> 一句话：**AllRoad —— 一个跑在 Linux 中枢上、从 Web / CLI / iPhone / Mac 任意入口都能无缝接入、共享同一份记忆与上下文的通用个人 AI 助手。**

---

## 0. 目录

1. 产品概述
2. 品牌与命名
3. 目标用户与核心场景
4. 核心功能清单
5. 总体架构
6. 技术选型（语言 / 框架）
7. 多端设计（Web / CLI / Apple）
8. 多端信息同步机制（核心）
9. Agent 核心设计
10. 数据模型
11. API 与通信契约
12. 部署架构（Linux）
13. 安全与权限
14. 工程目录结构（Monorepo）
15. 里程碑与迭代规划
16. 风险与挑战
17. 待确认事项（Open Questions）

---

## 1. 产品概述

### 1.1 定位

**AllRoad** 是一个**自托管、多端一体**的通用个人 AI 助手平台。它由一个部署在 **Linux 服务器**上的「中枢（Hub）」和四个客户端入口组成：**Web、CLI、iPhone App、Mac App**。

- 中枢负责：AI Agent 运行时、模型调用、工具执行、记忆与知识库、状态存储、实时同步网关。
- 客户端负责：交互呈现、本地缓存、离线队列、设备专属能力（如 CLI 的脚本化、Apple 端的系统集成与推送）。
- 所有端共享**同一个账号、同一份会话历史、同一份长期记忆**，任意一端发起的对话/任务，其余端**实时可见、可接力**。

### 1.2 核心理念

- **One Agent, Every Road（一个智能体，通途全域）**：以 Linux 中枢为唯一事实源，多端只是不同的「入口外壳」，而不是各自割裂的孤岛。
- **上下文连续性**：在手机上临时问的问题，回到 Mac 打开就是同一条会话的延续；在 CLI 里跑的长任务，Web 端能实时看到进度。
- **可自托管、数据自掌控**：模型可对接公有云 API，也可接入私有化模型；对话、记忆、文件都留在自己的服务器上。

### 1.3 与现有产品的差异

| 维度 | AllRoad | 常见云端助手 | 纯本地助手 |
| --- | --- | --- | --- |
| 多端接入 | Web+CLI+iPhone+Mac 原生 | 通常仅 Web/移动端 | 通常仅单机 |
| 信息同步 | 中枢统一、实时多端广播 | 平台内同步、封闭 | 无跨端或需第三方 |
| 数据归属 | 自托管，数据在本地服务器 | 厂商云 | 本地 |
| 扩展性 | 工具协议化（MCP）、可插拔模型 | 受限 | 受限 |

---

## 2. 品牌与命名

- **英文名**：AllRoad（读作 /ɔːl roʊd/）
- **中文名**：全域通途（内部/宣传可用）
- **Slogan**：*Every road leads to your agent.* / 「条条大路，皆通你的智能体。」
- **命名寓意**：无论你从哪条「路」——浏览器、终端、手机、电脑——进入，都是**同一个智能体、同一份上下文**。呼应「多平台共同使用、信息相互同步」的核心诉求。
- **视觉基调**：以「航线 / 道路汇聚到一点」为视觉隐喻，冷色科技蓝 + 中性灰，图标可用「多条路径汇聚成箭头/节点」的抽象符号。

---

## 3. 目标用户与核心场景

### 3.1 目标用户

- **个人极客 / 开发者**：想拥有一个可自托管、可扩展、跨设备统一的私人 AI 助手。
- **知识工作者**：需要随手记录、问答、任务执行，并在手机与电脑间无缝切换。
- **隐私敏感用户**：希望数据留在自己的服务器，而非厂商云。

### 3.2 核心场景

1. **跨端接续**：通勤路上用 iPhone 和助手聊一个方案 → 回到工位打开 Mac，同一条会话继续深入。
2. **终端自动化**：在 CLI 里让助手执行脚本、查日志、跑命令，Web 端同步看执行过程与结果。
3. **长任务托管**：让助手在 Linux 上跑一个耗时任务（整理资料、批量处理），各端随时查看进度、中途干预。
4. **统一记忆**：助手记住你的偏好、常用信息，在任意端都能调用（无需重复告知）。
5. **知识库问答**：上传文档，多端共享同一知识库进行检索问答。

> 说明：本文档按「**通用个人助手**」定位撰写，功能以对话、工具调用、记忆、知识库、多端同步为主线；不针对编程/办公做垂直特化（可作为后续可扩展方向）。

---

## 4. 核心功能清单

### 4.1 MVP（第一版必须具备）

| 模块 | 功能 | 说明 |
| --- | --- | --- |
| 账号与鉴权 | 登录/注册、JWT、设备管理 | 支持多设备登录、远程登出 |
| 对话 | 多会话、流式输出、Markdown 渲染 | 支持中断/重试 |
| Agent | 单轮/多轮工具调用、任务规划 | 基于 LangGraph 状态机 |
| 记忆 | 会话记忆 + 长期记忆（向量） | 跨端共享 |
| 多端同步 | 实时消息广播、离线增量回放 | WebSocket + 事件日志 |
| 客户端 | Web、CLI、iPhone、Mac 四端 MVP | 共享同一后端 |
| 模型接入 | 至少 1 个 OpenAI 兼容模型 | 统一 provider 抽象 |

### 4.2 增强版（后续迭代）

- 工具市场 / MCP 生态接入（搜索、日历、邮件、文件、代码执行等）
- 知识库 / RAG（文档上传、切分、检索）
- 多模型路由（按成本/能力自动选择模型）
- 语音输入输出（Apple 端）
- 推送通知（APNs）、系统级集成（Mac 菜单栏、iOS 小组件）
- 分享与协作（会话分享链接、只读视图）
- 审计日志、用量统计、成本看板

### 4.3 非目标（Non-goals，第一期不做）

- 多租户 SaaS / 团队协作空间
- 复杂的工作流可视化编排
- 自研大模型训练

---

## 5. 总体架构

### 5.1 架构分层总览

```
┌─────────────────────────────────────────────────────────────────────┐
│                          客户端层 Clients                              │
│   Web (Next.js/React)   CLI (Node/TS)   iOS & macOS (SwiftUI)         │
│   └─ 统一通过 生成的 SDK（TS / Swift）访问后端                          │
└───────────────┬─────────────────────────────────────────────────────┘
                │  HTTPS(REST) + WSS(实时事件流)
┌───────────────▼─────────────────────────────────────────────────────┐
│                        接入 / 网关层 Gateway                           │
│   API Gateway (FastAPI) · Auth(JWT/OAuth2) · Rate Limit              │
│   WebSocket Hub（实时广播） · Redis Pub/Sub（多实例扇出）              │
└───────────────┬─────────────────────────────────────────────────────┘
                │  内部 RPC / 队列
┌───────────────▼─────────────────────────────────────────────────────┐
│                    Agent 核心层（Python）                              │
│   Orchestrator(LangGraph) · LLM Provider 适配 · Tool Registry/MCP     │
│   Memory(短期+长期向量) · RAG 知识库 · Task Scheduler · Checkpoint     │
└───────────────┬─────────────────────────────────────────────────────┘
                │
┌───────────────▼─────────────────────────────────────────────────────┐
│                       数据 / 基础设施层                                │
│   PostgreSQL(业务) · Redis(缓存/队列/在线状态)                         │
│   pgvector/Qdrant(向量) · MinIO/OSS(文件) · Celery/Arq(异步任务)      │
└─────────────────────────────────────────────────────────────────────┘
```

### 5.2 关键设计原则

1. **单一事实源（Single Source of Truth）**：所有权威数据在中枢的 PostgreSQL；各端是「视图 + 本地缓存」，不做独立主库。
2. **无状态网关 + 有状态数据层**：API Gateway 可水平扩展，状态集中在 DB/Redis，便于扩容。
3. **契约先行（Contract-First）**：以 OpenAPI + 事件 JSON Schema 为单一契约源，自动生成各端 SDK，保证多端一致。
4. **事件驱动**：所有变更以「事件」形式落库并广播，天然支持多端实时同步与离线回放。
5. **Agent 可中断可恢复**：靠 LangGraph 的 checkpoint 持久化，长任务可暂停/续跑，且多端都能观察同一任务状态。

---

## 6. 技术选型（语言 / 框架）

### 6.1 选型总览

| 层 | 语言 | 核心框架 / 库 | 选型理由 |
| --- | --- | --- | --- |
| 后端服务 | Python 3.12+ | **FastAPI** + Uvicorn | 异步、原生 WebSocket、自动 OpenAPI、AI 生态最契合 |
| Agent 编排 | Python | **LangGraph**（+ LangChain 工具生态） | 状态机式 Agent，支持多步工具调用、检查点、可中断恢复 |
| 模型接入 | Python | 自研 Provider 适配层 + 官方/兼容 SDK | 统一封装 OpenAI 兼容、华为云 MaaS、Anthropic 等 |
| 数据访问 | Python | **SQLAlchemy 2.0** + Alembic | 成熟 ORM + 迁移 |
| 任务队列 | Python | **Celery**（Redis broker）/ 轻量可选 **Arq** | 长任务、异步工具执行 |
| 实时 | Python | FastAPI WebSocket + **Redis Pub/Sub** | 多实例实时广播 |
| 向量检索 | — | **pgvector**（初期）/ **Qdrant**（规模增长后） | 复用 Postgres 起步，平滑升级 |
| Web 前端 | TypeScript | **Next.js (React)** + Tailwind + shadcn/ui | SSR/SSG、组件生态、快速迭代 |
| Web 状态/请求 | TypeScript | Zustand + TanStack Query | 轻量状态与数据请求 |
| CLI | TypeScript | **Node.js + oclif**（或 Commander + Ink） | 复用 TS SDK、终端 UI 友好 |
| Apple 端 | Swift | **SwiftUI（Multiplatform）** | 一套代码构建 iOS + macOS |
| Apple 网络 | Swift | URLSession async/await + WebSocket + swift-openapi-generator | 生成型客户端，与后端契约一致 |
| 契约 | — | **OpenAPI 3.1** + JSON Schema（事件） | 单一契约源，生成多端 SDK |
| 部署 | — | **Docker / Docker Compose** → Kubernetes | 一致性交付，便于扩容 |
| 反向代理 | — | **Nginx / Caddy** | TLS、WebSocket 升级、静态资源 |
| 可观测 | — | Prometheus + Grafana + Loki | 指标、日志 |

### 6.2 为什么是「Python 后端 + TS 前端 + SwiftUI」

- **Python 做 Agent 核心**：当下绝大多数模型 SDK、Agent 编排框架（LangGraph/LlamaIndex 等）、向量/RAG 工具链以 Python 生态最全、迭代最快，适合作为「大脑」。
- **TypeScript 做 Web 与 CLI**：Web 与 CLI 可复用同一套 API SDK 与类型定义，开发效率高、类型安全；CLI 与 Web 共享 `api-client-ts` 包。
- **SwiftUI 做 Apple 端**：iOS 与 macOS 共用一套 SwiftUI 代码（Multiplatform target），原生体验、系统集成（通知/菜单栏/分享）最佳。
- **代价与对策**：多语言带来契约一致性问题——用「OpenAPI/JSON Schema 契约先行 + 自动生成 SDK」来消除。

### 6.3 版本基线（建议）

- Python 3.12、FastAPI 0.11x、LangGraph 最新稳定版、PostgreSQL 16、Redis 7、Node 20+/22 LTS、Next.js 14/15、Swift 5.9+/Xcode 15+。

---

## 7. 多端设计（Web / CLI / Apple）

### 7.1 Web 端

- **技术**：Next.js（App Router）+ TypeScript + Tailwind + shadcn/ui；Zustand 管本地 UI 状态，TanStack Query 管服务端数据。
- **能力**：多会话侧栏、流式对话、Markdown/代码高亮、文件上传、知识库管理、设备在线状态、设置面板。
- **实时**：浏览器原生 WebSocket 订阅事件流；断线自动重连 + 增量回放。
- **形态**：响应式，兼容桌面与移动浏览器；可作为「无需安装」的兜底入口。

### 7.2 CLI 端

- **技术**：Node.js + TypeScript，框架 oclif（或 Commander + Ink 做富终端 UI）。
- **命令示例（规划）**：
  - `allroad login` / `allroad chat`（交互式对话）
  - `allroad ask "..."`（一次性提问，支持管道：`cat log.txt | allroad ask "总结"`）
  - `allroad task run ...` / `allroad task watch <id>`（发起并监视长任务）
  - `allroad sync status`（查看本端同步游标/在线设备）
- **特点**：面向脚本化与自动化；复用 `packages/api-client-ts`，与 Web 共用类型；支持本地缓存与离线发件箱（outbox）。
- **与中枢关系**：CLI 可直连远端中枢，也可在本机起「本地守护进程」做缓存与转发。

### 7.3 Apple 端（iPhone + macOS）

- **技术**：Swift + SwiftUI，使用 **Multiplatform** target 一套代码产 iOS 与 macOS 两个 App。
- **网络**：`URLSession` async/await 调 REST；`URLSessionWebSocketTask` 订阅事件流；用 `swift-openapi-generator` 依据契约生成客户端。
- **共享模型**：OpenAPI 生成的 Swift 类型 + `Codable`。
- **平台差异化**：
  - iPhone：语音输入（Speech）、APNs 推送通知、分享扩展、小组件。
  - macOS：菜单栏常驻入口、全局快捷键唤起、系统通知、可拖拽文件到对话。
- **离线**：本地 CoreData/SwiftData 缓存 + 待同步队列，弱网时本地先展示，联网后与中枢对齐。

---

## 8. 多端信息同步机制（核心诉求）

> 这是「平台之间信息相互同步使用」的落地关键，单独详细设计。

### 8.1 总体思路

1. **中枢为唯一事实源**：所有写操作经网关落 PostgreSQL，并生成一条**事件（Event）**写入事件日志 `event_log`。
2. **事件广播**：事件经 Redis Pub/Sub 扇出到所有在线实例，再由各实例推送给订阅了该用户的 WebSocket 连接。
3. **多端订阅**：每个在线客户端持有一条 WebSocket，订阅自己账号下的事件频道。
4. **离线增量回放**：客户端记录 `last_seen_seq`；重连时带上游标，中枢返回该序列之后的所有事件（gap fill）。
5. **服务端定序**：事件带全局单调递增 `seq` 与服务端时间戳，保证多端看到一致顺序。

### 8.2 事件类型（示例）

| 事件 | 触发 | 载荷要点 |
| --- | --- | --- |
| `message.created` | 用户/助手产生一条消息 | conversation_id, message{id,role,content,seq,ts} |
| `message.delta` | 模型流式输出一个分片 | message_id, delta_text, seq |
| `agent.status` | Agent 进入/退出思考、调用工具 | conversation_id, status, tool_name |
| `conversation.updated` | 会话标题/元信息变更 | conversation_id, patch |
| `device.presence` | 设备上线/离线 | device_id, online |
| `task.progress` | 长任务进度 | task_id, percent, message |

### 8.3 时序（发送一条消息为例）

```
Client A(Web)                Gateway/Agent                     Client B(iPhone)
    │ POST /messages ───────────▶│                                  │
    │                            │ 落库 user msg → event_log        │
    │                            │ Redis Pub/Sub 广播               │
    │◀── message.created ────────┤──────────── message.created ────▶│
    │                            │ 调模型，逐 token 生成            │
    │◀── message.delta ... ──────┤──────────── message.delta ... ──▶│
    │                            │ 落库 assistant msg → event_log   │
    │◀── message.created(final)──┤──────────── message.created ────▶│
```

### 8.4 离线 / 弱网与冲突

- **增量同步**：`last_seen_seq` 游标 + 事件日志回放，实现「断线重连不丢消息」。
- **发件箱（Outbox）**：CLI / Apple 端弱网时先写入本地待发队列，联网后按序提交；消息以服务端 `seq` 为准定序。
- **冲突策略**：
  - 消息类（追加型）→ **服务端定序**即可，无需复杂合并。
  - 可编辑对象（笔记/设置）→ **last-write-wins + version**；后续如需要可升级为 CRDT/OT（列为进阶，不纳入 MVP）。
- **多端「接力」**：因同一 `conversation` 的事件对全端广播，Mac 上发起的长任务 iPhone 可实时看到进度并接管输入，实现真正的跨端接力。

### 8.5 在线状态与设备管理

- Redis 维护 `device presence`（心跳/TTL）。
- 用户可查看「哪些设备在线」，并可**远程登出**某一设备（吊销其 token + 断开 WS）。

---

## 9. Agent 核心设计

### 9.1 编排（Orchestrator / LangGraph）

一条对话的处理图（简化）：

```
[接收消息] → [意图理解] → [规划 plan] → ┬─(需工具)→ [调用工具] → [观察结果] → 回到plan
                                        └─(可直接答)→ [生成回复] → [写入记忆] → [结束]
```

- 以 LangGraph 图实现，节点状态持久化（checkpoint）到 DB，支持：
  - **中断恢复**：服务器重启或长任务暂停后可续跑。
  - **多端观察**：任务执行状态通过 `agent.status` / `task.progress` 事件广播到所有端。
  - **人工介入**：可在中途注入指令或取消。

### 9.2 工具系统（Tool Registry / MCP）

- **内置工具**：联网搜索、时间/日历、文件读写、代码执行（沙箱）、HTTP 请求等。
- **MCP（Model Context Protocol）**：以标准协议接入外部工具与数据源，提升可扩展性与生态兼容。
- **工具注册表**：每个工具声明 name/描述/参数 schema/权限级别；执行结果结构化，便于审计。
- **安全**：代码执行等高危工具在隔离容器/沙箱中运行，并做资源限额。

### 9.3 记忆

- **短期记忆**：会话上下文窗口管理，超长时做摘要压缩（rolling summary）。
- **长期记忆**：从对话中抽取「事实/偏好」写入向量库（pgvector），跨会话、跨端共享；检索时注入上下文。
- **记忆可视化/编辑（增强版）**：用户可查看、纠正、删除助手记住的内容。

### 9.4 模型接入与路由

- **Provider 抽象**：统一 `ChatProvider` 接口（chat/stream/embedding），屏蔽不同厂商差异。
- **支持对象**：OpenAI 兼容端点、华为云 MaaS（如 `huaweicloud-maas/...`）、Anthropic 等。
- **多模型路由（增强版）**：按任务复杂度/成本/时延，把请求路由到最合适的模型。

### 9.5 RAG 知识库（增强版）

- 文档上传 → 解析（PDF/Word/Markdown 等）→ 切分 → 向量化 → 入库。
- 检索增强：对话时按需检索用户知识库，引用来源回显。

---

## 10. 数据模型

### 10.1 核心表（关系型，PostgreSQL）

| 表 | 关键字段 | 说明 |
| --- | --- | --- |
| `users` | id, email, password_hash, created_at | 用户 |
| `devices` | id, user_id, name, platform, last_seen_at, revoked | 设备 |
| `sessions` | id, user_id, refresh_token_hash, device_id, expires_at | 登录会话 |
| `conversations` | id, user_id, title, created_at, updated_at | 会话 |
| `messages` | id, conversation_id, role, content, seq, created_at | 消息（seq 为会话内序号） |
| `event_log` | id, user_id, type, payload(jsonb), seq, created_at | 事件日志（全局 seq，用于回放） |
| `tasks` | id, user_id, conversation_id, status, progress, result | 长任务 |
| `tool_runs` | id, message_id, tool_name, args(jsonb), result(jsonb), status | 工具调用记录 |
| `documents` | id, user_id, filename, status | 知识库文档 |
| `chunks` | id, document_id, content, embedding(vector) | 文档分块 + 向量 |
| `memories` | id, user_id, kind, content, embedding(vector) | 长期记忆 |

### 10.2 存储分工

- **PostgreSQL**：业务数据 + 事件日志 + 向量（pgvector）。
- **Redis**：缓存、Pub/Sub、任务队列 broker、在线状态。
- **对象存储（MinIO/OSS）**：上传文件、附件、导出产物。

---

## 11. API 与通信契约

### 11.1 REST（示例，OpenAPI 自动生成）

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/v1/auth/login` | 登录，返回 access/refresh token |
| POST | `/v1/auth/refresh` | 刷新令牌 |
| GET | `/v1/devices` | 设备列表 |
| DELETE | `/v1/devices/{id}` | 远程登出设备 |
| GET | `/v1/conversations` | 会话列表 |
| POST | `/v1/conversations` | 新建会话 |
| GET | `/v1/conversations/{id}/messages` | 历史消息 |
| POST | `/v1/conversations/{id}/messages` | 发送消息，触发 Agent（流式结果走 WS/SSE） |
| POST | `/v1/files` | 上传文件 |
| GET | `/v1/models` | 可用模型列表 |

### 11.2 WebSocket（实时事件流）

- 端点：`wss://<host>/v1/stream?token=<jwt>&cursor=<last_seen_seq>`
- 客户端 → 服务端：`ping`、`ack {seq}`、`cancel {conversation_id}`
- 服务端 → 客户端：`message.created` / `message.delta` / `agent.status` / `task.progress` / `device.presence`

### 11.3 契约驱动

- `contracts/openapi.yaml`（REST）与 `contracts/events.schema.json`（事件）为唯一事实源。
- CI 中校验并自动生成：`packages/api-client-ts`、`packages/api-client-swift`，以及前端/CLI/Apple 的类型。

---

## 12. 部署架构（Linux）

### 12.1 单机部署（开发 / 个人服务器，优先）

`Docker Compose` 编排以下服务：

```
nginx (TLS + WS 升级 + 静态资源)
  ├── api            (FastAPI 网关, 多副本)
  ├── agent-worker   (LangGraph 执行器)
  ├── celery-worker  (异步任务/工具)
  ├── postgres       (含 pgvector)
  ├── redis          (缓存/队列/PubSub)
  ├── qdrant         (可选，向量)
  └── minio          (可选，对象存储)
```

### 12.2 生产扩展

- 网关与 worker 水平扩容（无状态 / 队列消费）。
- 数据层：Postgres 主从、Redis 哨兵/集群、对象存储独立化。
- 可选迁移到 Kubernetes（Helm chart）。
- 可观测：Prometheus（指标）+ Grafana（看板）+ Loki（日志）；错误追踪可接 Sentry。

### 12.3 CI/CD

- GitHub Actions：lint（ruff/eslint/swiftformat）、类型检查（mypy/tsc）、单测、构建镜像、部署。
- 环境区分：dev / staging / prod。

---

## 13. 安全与权限

- **鉴权**：JWT（短效 access + 长效 refresh），密码 Argon2 哈希；OAuth2 可扩展第三方登录。
- **设备级令牌**：每设备独立 refresh token，可单独吊销、远程登出。
- **传输安全**：全链路 TLS（对外 HTTPS/WSS）。
- **数据安全**：敏感字段加密存储；密钥用环境变量/密钥管理，不入库不入仓。
- **工具执行安全**：代码执行等在高隔离沙箱（容器/受限运行时）中进行，含资源与网络限制。
- **访问控制**：速率限制、审计日志（谁在何时调用了什么工具）。
- **合规**：数据自托管，用户可导出/删除自己的数据（增强版提供）。

---

## 14. 工程目录结构（Monorepo 规划）

```
AllRoad/
├── AllRoad-产品与技术方案.md     # 本文档
├── README.md                     # 项目入口说明（后续补）
├── contracts/                    # 单一契约源
│   ├── openapi.yaml              # REST 契约
│   └── events.schema.json        # 事件契约
├── backend/                      # Python：网关 + Agent
│   ├── app/                      # FastAPI 应用（路由/鉴权/WS）
│   ├── agent/                    # LangGraph 编排、工具、记忆、RAG
│   ├── providers/                # LLM Provider 适配层
│   ├── models/                   # SQLAlchemy 模型
│   ├── migrations/               # Alembic
│   └── tests/
├── apps/
│   ├── web/                      # Next.js + TS 前端
│   ├── cli/                      # Node/TS CLI（oclif）
│   └── apple/                    # SwiftUI（iOS + macOS，Multiplatform）
├── packages/
│   ├── api-client-ts/            # 由契约生成的 TS SDK
│   └── api-client-swift/         # 由契约生成的 Swift SDK
├── deploy/                       # docker-compose / k8s / nginx
└── docs/                         # 架构图、ADR、接口文档
```

> 说明：以上为目录规划，**本期不创建代码文件**。

---

## 15. 里程碑与迭代规划

| 里程碑 | 目标 | 交付物 |
| --- | --- | --- |
| **M0 需求与架构** | 本文档定稿、关键决策对齐 | 产品与技术方案（本文档） |
| **M1 中枢 MVP** | FastAPI 网关 + LangGraph Agent + 记忆 + 契约 | 可对话的后端 API + 流式输出 |
| **M2 Web 端 MVP** | Next.js 前端接入 | 多会话、流式对话、Markdown |
| **M3 多端实时同步** | WebSocket 事件流 + 离线回放 | Web/CLI 多端实时一致 |
| **M4 CLI** | oclif CLI + 复用 SDK | 命令行对话/任务/管道 |
| **M5 Apple 客户端** | SwiftUI iOS+macOS | 两端 App（对话+同步+推送） |
| **M6 工具与 RAG** | MCP 工具、知识库、多模型路由 | 增强能力 |
| **M7 生产化** | 安全加固、可观测、部署 | 可稳定自托管运行 |

> 优先级建议：先打通「一个端 + 中枢 + 同步骨架」，再逐端铺开——确保同步机制在最小闭环里先被验证。

---

## 16. 风险与挑战

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| 多端一致性与离线冲突 | 数据错乱、体验割裂 | 服务端定序 + 事件日志回放 + 游标同步；可编辑对象用 LWW，进阶再上 CRDT |
| 契约漂移（多语言多端） | 各端行为不一致 | 契约先行 + 自动生成 SDK + CI 校验 |
| 流式/长任务状态管理 | 断线丢消息、进度不可见 | 事件化 + checkpoint + WS 断线重连回放 |
| LLM 成本与延迟 | 体验与费用 | 多模型路由、缓存、流式、上下文压缩 |
| Apple 端审核与跨平台复用 | 上架/体验 | SwiftUI Multiplatform 复用 + 合规审查 |
| 自托管运维复杂度 | 部署门槛高 | Docker Compose 一键部署 + 文档 + 可观测 |
| 工具执行安全 | 服务器被滥用 | 沙箱隔离 + 权限分级 + 审计 |

---

## 17. 待确认事项（Open Questions）

以下问题建议在进入 M1 前进一步对齐（本期先记录，不阻塞文档定稿）：

1. **模型供给**：主要用公有云 API（OpenAI 兼容 / 华为云 MaaS），还是也要接入本地私有模型？（影响 provider 优先级）
2. **登录方式**：仅邮箱+密码，还是需要 OAuth2/第三方登录（Apple/Google）？（Apple 端上架若含第三方登录，通常需提供 Sign in with Apple）
3. **Apple App 分发**：上架 App Store，还是仅自用（TestFlight / 开发者签名）？
4. **多用户**：第一版是否只服务「单用户/家庭」，还是从一开始就支持多用户账号体系？
5. **同步进阶**：是否需要「本地优先（Local-first）+ 离线可写」的强离线能力，还是先做「在线实时 + 断线只读回放」？
6. **部署环境**：目标 Linux 服务器规格与是否需要公网访问（涉及域名、证书、Nginx 配置）。

---

## 附：命名与一句话总结

> **AllRoad —— 条条大路，皆通你的智能体。**
> 一个 Linux 中枢（Python/FastAPI + LangGraph 为大脑）、四端接入（Web/Next.js、CLI/Node-TS、iPhone&Mac/SwiftUI）、以「事件驱动 + 契约先行」实现多端实时同步与上下文连续的自托管通用个人 AI 助手。