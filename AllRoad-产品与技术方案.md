# AllRoad · 产品与技术方案（PRD + 技术设计）

> 文档版本：v0.5（草案）
> 更新日期：2026-12-08
> 状态：需求与架构设计阶段（界面原型定稿中，代码暂停）
> 一句话：**AllRoad —— 一个跑在 Linux 中枢上、从 Web / CLI / iPhone / Mac(PWA) 任意入口都能无缝接入、共享同一份记忆与上下文的多智能体个人 AI 助手平台。**
>
> **版本变更摘要**
> - v0.2：补充多用户并发/容量；细化同账号/同会话/同记忆的存储落地；新增 Web 安全防护；知识库改**外置接入**；新增**多模型管理**。
> - v0.3：确认**小团队 ~100 并发**、引入**管理员/成员 RBAC**；模型**每用户自配**；知识库首选 **RAGFlow**，**连接器密钥归管理员**。
> - v0.4：初始管理员用**初始化脚本**；登录**仅邮箱+密码**；Apple 仅自用；RAGFlow 地址**先预留**。
> - **v0.5（当前）**：**定案砍掉 Mac 原生 App，Mac 由 Web/PWA 覆盖（M5 仅 iPhone 原生）**；新增**多智能体产品模型**（智能体为一等公民）；新增 **Skill 能力包**（管理员模板 + 成员自建，独立资源被智能体选择）；Agent 内核定案为**自研 LangGraph 编排 + 可插拔工具**（开源 agent 经 MCP 作为工具接入，不替换内核）。

---

## 0. 目录

1. 产品概述
2. 品牌与命名
3. 目标用户与核心场景
4. 核心功能清单
5. 总体架构（含并发与容量模型）
6. 技术选型（语言 / 框架）
7. 多端设计（Web / CLI / iPhone / Mac-PWA）
8. 多端信息同步机制（核心）
9. Agent 核心设计（编排 / 多智能体 / Skill / 多模型 / 外置知识库）
10. 数据模型
11. API 与通信契约
12. 部署架构（Linux）
13. 安全与权限（含 RBAC 与 Web 防护）
14. 工程目录结构（Monorepo）
15. 里程碑与迭代规划
16. 风险与挑战
17. 已确认决策与待确认事项

---

## 1. 产品概述

### 1.1 定位

**AllRoad** 是一个**自托管、多端一体、多用户**的多智能体 AI 助手平台。它由部署在 **Linux 服务器**上的「中枢（Hub）」和四个客户端入口组成：**Web、CLI、iPhone App、Mac（Web/PWA，不做原生 App）**。

- **智能体（Agent）是一等公民**：用户可创建多个智能体，各自拥有人设（系统提示词/语气/开场白）、技能（Skill）、知识库绑定、模型绑定、工具白名单与可见性；管理员可发布「系统智能体」供全员使用。
- 中枢负责：Agent 编排运行时、模型管理与调用、工具执行、记忆、外置知识库连接、状态存储、实时同步网关。
- 客户端负责：交互呈现、本地缓存、离线队列、设备专属能力（CLI 脚本化、iPhone 语音/推送）。
- 每个账号共享**同一份会话历史、同一份长期记忆**，任意一端发起的对话/任务，其余端**实时可见、可接力**。
- 面向**小团队（约 100 人）**：账号间数据严格隔离（`user_id` + RLS），设**管理员/成员**两种角色。

### 1.2 核心理念

- **One Agent, Every Road**：Linux 中枢为唯一事实源，多端只是「入口外壳」。
- **上下文连续性**：手机上的问题回到 Mac 可续写；CLI 里的长任务 Web 端实时看到进度。
- **可自托管、数据自掌控**：模型密钥、对话、记忆、文件都留在自己的服务器；模型调用发生在**服务器侧**（密钥不下发设备）。
- **可插拔**：模型、知识库、工具、乃至外部开源 agent（经 MCP 作为工具接入）都是可插拔资源。
- **权责分明**：管理员治理平台资源（成员/知识库连接器/系统智能体/审计），成员自主配置自己的模型与智能体。

### 1.3 与现有产品的差异

| 维度 | AllRoad | 常见云端助手 | 纯本地助手 |
| --- | --- | --- | --- |
| 多端接入 | Web+CLI+iPhone+Mac(PWA) | 通常仅 Web/移动端 | 通常仅单机 |
| 信息同步 | 中枢统一、实时多端广播 | 平台内同步、封闭 | 无跨端或需第三方 |
| 数据归属 | 自托管，数据在本地服务器 | 厂商云 | 本地 |
| 权限模型 | 管理员/成员 RBAC、行级隔离 | 受限 | 无 |
| 模型 | 多 provider 并存、**每用户自配** | 受限 | 受限 |
| 智能体 | 多智能体 + Skill 能力包 | 单一助手或预设角色 | 单一 |
| 知识库 | **管理员统一外接**（RAGFlow 等） | 内置、封闭 | 需自行拼装 |

---

## 2. 品牌与命名

- **英文名**：AllRoad（读作 /ɔːl roʊd/）
- **中文名**：全域通途（内部/宣传可用）
- **Slogan**：*Every road leads to your agent.* / 「条条大路，皆通你的智能体。」
- **命名寓意**：无论从哪条「路」——浏览器、终端、手机、电脑——进入，都是**同一个智能体、同一份上下文**。
- **视觉基调**：「多路径汇聚到一点」为隐喻，冷色科技蓝 + 中性灰。

---

## 3. 目标用户与核心场景

### 3.1 目标用户

- **小团队（约 100 人）**：团队统一托管，管理员治理，成员各自使用。
- **个人极客 / 开发者**：自托管、可扩展、跨设备统一。
- **知识工作者 / 隐私敏感组织**：数据留在自己服务器，账号间严格隔离。

### 3.2 核心场景

1. **多智能体分工**：创建「代码评审」「会议纪要」「周报助手」等多个智能体，各自人设/技能/知识库/模型；团队共享管理员发布的系统智能体。
2. **跨端接续**：iPhone 上聊方案 → Mac(PWA) 上继续同一条会话。
3. **终端自动化**：CLI 让智能体执行脚本/查日志，Web 端同步看过程。
4. **长任务托管**：Linux 上跑耗时任务，各端实时看进度、可中途干预/接力。
5. **统一记忆**：助手记住偏好与常用信息，任意端调用。
6. **团队知识问答**：管理员统一接入 RAGFlow，成员共享检索，回复带来源。
7. **多模型协同**：成员各自配置模型（大模型对话、小模型摘要、专用嵌入），按功能绑定、随时切换。

---

## 4. 核心功能清单

### 4.1 MVP（第一版必须具备）

| 模块 | 功能 | 说明 |
| --- | --- | --- |
| 账号与鉴权 | 登录、JWT、设备管理 | 多用户、多设备、远程登出；**仅邮箱+密码** |
| 角色与权限 | 管理员/成员 RBAC、成员邀请 | 管理员治理，成员受限使用 |
| **多智能体** | 创建/编辑/切换智能体 | 人设/技能/知识库/模型/可见性；**每用户自建 + 管理员发系统智能体** |
| **Skill 技能包** | 创建/管理/被智能体选择 | 独立资源（提示词+工具+知识库+模型），管理员模板 + 成员自建 |
| 对话 | 多会话、流式输出、Markdown | 支持中断/重试；会话归属智能体 |
| Agent | 工具调用、任务规划 | 自研 LangGraph 编排 + 可插拔工具 |
| 记忆 | 会话记忆 + 长期记忆（向量） | 跨端、跨会话共享 |
| 多端同步 | 实时消息广播、离线增量回放 | WebSocket + 事件日志（Outbox） |
| 客户端 | Web、CLI、iPhone 三端 MVP（Mac 用 Web/PWA） | 共享同一后端 |
| 多模型管理 | 多 provider、切换、按功能绑定 | **每用户自配**；OpenAI 兼容 |
| 知识库（外置） | 接入外部知识库（**RAGFlow 首选**） | **管理员配置密钥**，成员只读使用 |
| 审计 | 关键操作审计日志 | 管理员可查 |

### 4.2 增强版（后续迭代）

- 工具市场 / MCP 生态接入（含把 opencode 等开源 coding agent 作为工具/执行器接入）
- 多知识库连接器（Dify / FastGPT / QAnything 等，仍管理员统一配置）
- 多模型智能路由（按成本/能力/时延自动选择）+ fallback 健康检查
- 语音输入输出（iPhone）、APNs 推送、小组件
- 分享与协作（会话分享链接、只读视图）
- 用量统计、成本看板、配额管理
- Mac 菜单栏极轻小工具（仅当确有需求时）

### 4.3 非目标（Non-goals）

- **Mac 原生 App**（已定案砍掉，由 Web/PWA 覆盖）
- 平台内自建 RAG 引擎（文档切分/向量化），改为外置接入
- 多租户 SaaS 计费体系
- 复杂工作流可视化编排
- 自研大模型训练

---

## 5. 总体架构

### 5.1 架构分层总览

```
┌─────────────────────────────────────────────────────────────────────┐
│                          客户端层 Clients（全部为瘦客户端）            │
│   Web (Next.js/React，含 Mac PWA)   CLI (Node/TS)   iPhone (SwiftUI)  │
│   └─ 统一通过 生成的 SDK（TS / Swift）访问后端，不运行 Agent 内核      │
└───────────────┬─────────────────────────────────────────────────────┘
                │  HTTPS(REST) + WSS(实时事件流)
┌───────────────▼─────────────────────────────────────────────────────┐
│                        接入 / 网关层 Gateway                           │
│   API Gateway (FastAPI, 无状态多副本) · Auth(JWT) · RBAC · Rate Limit │
│   WebSocket Hub（实时广播） · Redis Pub/Sub（多实例扇出）               │
└───────────────┬─────────────────────────────────────────────────────┘
                │  内部 RPC / 队列
┌───────────────▼─────────────────────────────────────────────────────┐
│           Agent 核心层（Python，中枢单内核，可多 worker）              │
│   自研编排(LangGraph) · 多智能体/人设 · Skill · Model Router           │
│   Tool Registry/MCP（可插拔，含外接开源 agent） · Memory(短期+长期)    │
│   Knowledge Connector(外置知识库) · Task Scheduler · Checkpoint       │
└───────────────┬─────────────────────────────────────────────────────┘
                │  （模型调用发生在服务器侧，密钥不下发设备）
┌───────────────▼─────────────────────────────────────────────────────┐
│                       数据 / 基础设施层                                │
│   PostgreSQL(业务+事件日志, 含 RLS) · Redis(缓存/队列/PubSub/限流)     │
│   pgvector(记忆向量) · MinIO/OSS(文件) · Celery/Arq(异步任务)          │
│   ── 外部：LLM Provider(s，每用户) / 知识库平台(RAGFlow，管理员) ──    │
└─────────────────────────────────────────────────────────────────────┘
```

### 5.2 关键设计原则

1. **单一事实源**：权威数据在中枢 PostgreSQL；各端是「视图 + 本地缓存」。
2. **中枢单内核 + 全瘦客户端**：Agent 内核只有一份跑在中枢；模型调用在服务器侧（密钥不下发）。
3. **无状态网关 + 有状态数据层**：网关可水平扩展。
4. **契约先行**：OpenAPI + 事件 JSON Schema 为单一契约源，生成 TS/Swift SDK。
5. **事件驱动 + Outbox**：业务写入与事件写入同事务，事件可靠投递，支持多端同步与离线回放。
6. **多用户行级隔离 + RBAC**：`user_id` 强制过滤 + PostgreSQL RLS 兜底。
7. **可插拔**：模型、知识库、工具、外部 agent 均为可插拔资源。
8. **Agent 可中断可恢复**：LangGraph checkpoint 持久化。

### 5.3 并发与容量模型

> **结论：面向小团队 ~100 人并发，架构原生支持；实际上限取决于「部署规格 + 上游模型配额」。**

#### 5.3.1 各环节瓶颈与对策

| 环节 | 瓶颈点 | 对策 |
| --- | --- | --- |
| HTTP/REST | 单实例 CPU/连接数 | 网关无状态，多副本 + Nginx 负载均衡 |
| WebSocket 长连接 | 单进程 FD/内存 | 单实例约 5k–10k 连接；多实例 + Redis 扇出 |
| LLM 调用 | **上游 API 速率限制（真正瓶颈）** | 队列 + 并发闸门；每用户自配多 provider/key |
| 数据库 | 连接数、写热点 | 连接池 + PgBouncer；事件表分区 |
| 异步任务 | worker 数量 | Celery worker 水平扩展 |

#### 5.3.2 目标容量

| 规模 | 同时在线 | 部署 |
| --- | --- | --- |
| 个人/家庭 | ≤ 20 | 单机 Docker Compose（4C8G） |
| **小团队（目标）** | **~100** | 2–4 台应用机 或 8C16G 单机 + 独立 DB |
| 大型 | 1000+ | Kubernetes + DB 主从 + Redis 集群 |

- **当前开发环境**：中枢 121.40.40.75（Ubuntu 24.04 Server / 2C2G / 40G）为**个人开发低配**，按 `docs/environments/01-中枢服务器-Linux.md` §9 低配模式运行（swap 2G、各服务限内存/CPU、uvicorn 单 worker、RAGFlow 严禁同机、模型走云端 API）。

#### 5.3.3 隔离与公平性

- 每用户/设备维度**令牌桶限流与配额**（Redis）。
- 长任务进队列按优先级调度，不阻塞交互式对话。
- 数据层行级隔离（`user_id` + RLS）。

---

## 6. 技术选型（语言 / 框架）

### 6.1 选型总览

| 层 | 语言 | 核心框架 / 库 | 选型理由 |
| --- | --- | --- | --- |
| 后端服务 | Python 3.12+ | **FastAPI** + Uvicorn | 异步、原生 WebSocket、自动 OpenAPI、AI 生态契合 |
| Agent 编排 | Python | **LangGraph**（自研编排） | 状态机、检查点、可中断恢复；开源 agent 经 MCP 作工具接入而非内核 |
| 多模型管理 | Python | 自研 Provider 适配层 + **Model Router** | 多 provider 并存、切换、按功能绑定、fallback |
| 知识库接入 | Python | **Knowledge Connector 适配层**（RAGFlow 等） | 外置接入，管理员配置 |
| 数据访问 | Python | **SQLAlchemy 2.0** + Alembic | 成熟 ORM + 迁移 |
| 任务队列 | Python | **Celery**（Redis broker）/ 轻量 Arq | 长任务、异步工具执行 |
| 实时 | Python | FastAPI WebSocket + **Redis Pub/Sub** | 多实例实时广播 |
| 记忆向量 | — | **pgvector**（初期）/ Qdrant（规模化） | 复用 Postgres 起步 |
| Web 前端 | TypeScript | **Next.js (React)** + Tailwind + shadcn/ui | SSR/SSG、组件生态；**PWA 覆盖 Mac** |
| Web 状态/请求 | TypeScript | Zustand + TanStack Query | 轻量状态与数据请求 |
| CLI | TypeScript | **Node.js + oclif**（或 Commander + Ink） | 复用 TS SDK、终端 UI |
| iPhone 端 | Swift | **SwiftUI（仅 iPhone）** | 原生体验、APNs/语音/小组件；**Mac 不做原生** |
| iPhone 网络 | Swift | URLSession async/await + WebSocket + swift-openapi-generator | 与后端契约一致 |
| 契约 | — | **OpenAPI 3.1** + JSON Schema（事件） | 单一契约源，生成多端 SDK |
| 部署 | — | **Docker / Docker Compose** → Kubernetes | 一致性交付、便于扩容 |
| 反向代理/防护 | — | **Nginx / Caddy** + WAF（可选） | TLS、WS 升级、限流 |
| 可观测 | — | Prometheus + Grafana + Loki | 指标、日志、告警 |

### 6.2 为什么是「Python 后端 + TS 前端 + SwiftUI(iPhone)」

- **Python 做 Agent 核心**：模型 SDK、Agent 编排、向量工具链生态最全。
- **TypeScript 做 Web 与 CLI**：复用同一套 API SDK 与类型；PWA 让 Mac 零额外成本获得「类原生」体验（程序坞图标/独立窗口/通知）。
- **SwiftUI 只做 iPhone**：原生体验与系统集成最佳；**Mac 砍原生**（2026-12 定案）——Web/PWA 覆盖 ~95% 场景，原生独有仅菜单栏/全局快捷键，将来如确有需要再做极轻菜单栏小工具，不维护整套桌面端。
- **代价与对策**：多语言契约一致性 → 「契约先行 + 自动生成 SDK」消除。

### 6.3 版本基线

- Python 3.12、FastAPI 0.11x、LangGraph 最新稳定版、PostgreSQL 16、Redis 7、Node 20+/22 LTS、Next.js 14/15、Swift 5.9+/Xcode 15+。

---

## 7. 多端设计（Web / CLI / iPhone / Mac-PWA）

### 7.1 Web 端（含 Mac 场景）

- **技术**：Next.js（App Router）+ TS + Tailwind + shadcn/ui；Zustand + TanStack Query。
- **能力**：**智能体中心（创建/编辑/切换）**、按智能体分组的会话侧栏（**点击展开/收起**）、流式对话、Markdown/代码高亮、文件上传、模型/知识库/Skill 切换、设备在线状态、设置；管理员另有管理后台（成员/系统智能体/连接器/审计/用量）。
- **实时**：WebSocket 订阅事件流；断线重连 + 增量回放。
- **PWA**：支持「安装为应用」（程序坞/独立窗口/离线缓存/通知），**作为 Mac 端的正式形态**。
- **安全（前端侧）**：严格 CSP、输出转义与 Markdown 白名单渲染、Token 存 HttpOnly Cookie 或内存。

### 7.2 CLI 端

- **技术**：Node.js + TypeScript，oclif（或 Commander + Ink）。
- **命令示例（规划）**：
  - `allroad login` / `allroad chat`
  - `allroad agent list|use|create|edit`（多智能体）
  - `allroad skill list|create`
  - `allroad ask "..."`（支持管道）
  - `allroad task run ...` / `allroad task watch <id>`
  - `allroad model list|use <id>` / `allroad kb list` / `allroad sync status`
- **特点**：脚本化/自动化；复用 `packages/api-client-ts`；本地缓存与离线发件箱。

### 7.3 iPhone 端（原生）与 Mac（Web/PWA）——已定案

- **iPhone（原生 SwiftUI）**：单列对话、语音输入（Speech）、APNs 推送、小组件；顶部可切换智能体（底部弹出面板）；SwiftData 本地缓存 + 待同步队列。
- **Mac（不做原生 App）**：直接使用 Web/PWA——浏览器「安装为应用」后获得程序坞图标、独立窗口、系统通知；支持文件拖入对话。将来如需菜单栏常驻/全局快捷键，再单独做**极轻的菜单栏小工具**（不承载完整对话）。
- **离线（两端一致策略）**：本地缓存 + 待同步队列，联网后以服务端 `seq` 为准对齐。

---

## 8. 多端信息同步机制（核心诉求）

> 这是「同一账号、同一份会话历史、同一份长期记忆，任意一端发起，其余端实时可见、可接力」的落地关键。

### 8.1 总体思路

1. **中枢为唯一事实源**：所有写操作经网关落 PostgreSQL，并生成一条**事件**写入 `event_log`。
2. **Outbox 模式**：业务数据与事件在**同一事务**内写入，后台 Relay 投递到 Redis Pub/Sub，保证「数据写了，事件一定发」。
3. **事件广播**：Pub/Sub 扇出到所有在线实例，各实例推给订阅该用户的 WebSocket。
4. **多端订阅**：每个在线客户端一条 WebSocket，订阅自己账号的事件频道。
5. **离线增量回放**：客户端记录 `last_seen_seq`；重连带游标，中枢返回 `seq > cursor` 的事件（gap fill）。
6. **服务端定序**：事件带**用户内全局单调递增 `seq`** + 服务端时间戳。

### 8.2 事件类型（示例）

| 事件 | 触发 | 载荷要点 |
| --- | --- | --- |
| `message.created` | 产生一条消息 | conversation_id, message{...} |
| `message.delta` | 模型流式输出分片（不落库） | message_id, delta_text |
| `agent.status` | Agent 思考/调工具 | conversation_id, status, tool_name |
| `conversation.updated` | 会话元信息变更 | conversation_id, patch |
| `memory.updated` | 长期记忆变更 | memory_id, kind, digest |
| `device.presence` | 设备上线/离线 | device_id, online |
| `task.progress` | 长任务进度 | task_id, percent |
| `kb.updated` | 管理员变更知识库连接器 | connector_id, enabled |

### 8.3 时序（发送一条消息为例）

```
Client A(Web)                Gateway/Agent                     Client B(iPhone)
    │ POST /messages ───────────▶│                                  │
    │                            │ 事务: 落库 user msg + event_log  │
    │                            │ Outbox 投递 → Redis Pub/Sub      │
    │◀── message.created ────────┤──────────── message.created ────▶│
    │                            │ 调模型，逐 token 生成            │
    │◀── message.delta ... ──────┤──────────── message.delta ... ──▶│
    │                            │ 事务: 落库 assistant msg + event │
    │◀── message.created(final)──┤──────────── message.created ────▶│
```

### 8.4 离线 / 弱网与冲突

- **增量同步**：`last_seen_seq` 游标 + 事件日志回放 → 断线重连不丢消息。
- **客户端 Outbox**：弱网先写本地待发队列，联网按序提交；以服务端 `seq` 定序。
- **冲突策略**：消息类（追加型）→ 服务端定序；可编辑对象 → last-write-wins + version（进阶可上 CRDT，非 MVP）。
- **多端「接力」**：同一 `conversation` 事件对全端广播，Mac 上发起的长任务 iPhone 可实时看进度并接管输入。

### 8.5 在线状态与设备管理

- Redis 维护 `device presence`（心跳/TTL）；用户可查看在线设备并**远程登出**。

### 8.6 存储落地要点

- **写路径**：业务事务内 ①写业务表 ②写 `event_log`（seq 由 `users.event_seq` 原子自增分配）③COMMIT；后台 Relay 轮询未投递事件 → Pub/Sub → 标记 `delivered_at`。
- **读路径**：首次/重连 `GET /messages?after_seq=` + `WS ?cursor=`；本地缓存仅供离线渲染，以服务端 `seq` 为准。
- **记忆一致**：记忆写入中枢 → `memory.updated` 广播；检索在 Agent 侧统一执行，多端行为天然一致。
- **治理**：`event_log` 按月/user 哈希分区，保留窗口 30/90 天；`message.delta` 不落库。

---

## 9. Agent 核心设计

### 9.1 编排（自研 LangGraph，已定案）

```
[接收消息] → [加载智能体配置(人设/Skill/知识库/模型)] → [组装上下文] → [规划] ─┬→(需工具)→ [调用工具] → [观察] → 回到规划
                                                                              └→(可直接答)→ [流式生成] → [写入记忆/用量] → [结束]
```

- LangGraph 图 + checkpoint 持久化：**中断恢复**、**多端观察**（`agent.status`/`task.progress` 广播）、**人工介入/取消**。
- **为什么不套用开源 agent（如 opencode）作内核**：它们面向单机编程场景，缺多用户/RBAC/多端同步/治理；且语言栈不符。**开源 agent 的能力经 MCP/子进程作为「工具/执行器」接入**，不替换内核（已定案 D17）。

### 9.2 多智能体（一等公民，v0.5 新增）

- **配置模型**：基本（名称/图标/简介）· 人设（系统提示词/语气/开场白）· 技能（多选 Skill）· 知识库（多选，管理员开放的）· 模型（默认模型 + 参数：温度/上下文/流式）· 工具白名单 · 可见性。
- **归属与共享（已确认）**：**每用户自建（私有/团队共享）+ 管理员发布系统智能体**。
- **关系**：智能体 1—N 会话（`conversations.agent_id`）；智能体 N—N Skill；智能体 N—N 知识库。
- **运行时**：进入会话即加载该智能体配置 → 注入人设与 Skill 提示词 → 按绑定选模型与知识库。

### 9.3 Skill 技能包（v0.5 新增，已确认）

- **定位**：比工具高一层的「能力包」= 系统提示词 + 工具白名单 + 知识库绑定 + 模型绑定。
- **归属（已确认）**：**独立资源，可被多个智能体选择复用**；管理员提供系统级模板 + 成员可自建。
- **运行时**：智能体选中 Skill → 注入其提示词、开放其工具/知识库、可覆盖模型。

### 9.4 工具系统（Tool Registry / MCP）

- **内置工具**：联网搜索、时间/日历、文件读写、代码执行（沙箱）、HTTP 请求、知识库检索。
- **MCP**：以标准协议接入外部工具与数据源；**外部开源 agent（opencode 等）作为工具/执行器接入**。
- **安全**：高危工具在隔离沙箱运行，资源与网络限制；工具执行结构化记录（`tool_runs`）。

### 9.5 记忆

- **短期**：上下文窗口管理，超长摘要压缩（rolling summary）。
- **长期**：抽取事实/偏好入向量库（pgvector），跨会话/跨端共享；增强版提供可视化编辑。

### 9.6 多模型管理（每用户自配，已确认）

- **三层**：Provider（供应商，归属用户）→ Model（模型，带能力标签）→ Binding（功能→模型 + fallback：主对话/标题/摘要/记忆抽取/Embedding/工具规划）。
- **切换**：全局默认 + 会话级覆盖；Model Router 按能力/可用性/成本选型，失败自动 fallback。
- **安全**：`api_key` 加密存储、永不回显、按用户隔离。

### 9.7 知识库外置接入（RAGFlow 首选，管理员密钥，已确认）

- **不在本平台内建 RAG**；平台只做「连接器管理 + 检索编排 + 结果注入」。
- **统一连接器协议**：`list_knowledge_bases / retrieve / health_check / ingest(可选)`；首个适配器 `RagflowAdapter`，后续平台加 adapter 即可。
- **归属**：连接器为**系统级资源，管理员创建维护**（密钥加密、不回显）；成员只读使用。
- **地址预留（已确认）**：`endpoint` 可空、连接器保持未激活；部署后管理员填地址+Key、测试通过再启用。

---

## 10. 数据模型

> 详细 DDL 见 `contracts/schema.sql`（v0.4）；v0.5 新增多智能体/Skill 表，**待同步更新契约**（见 §17.2）。

### 10.1 核心表（PostgreSQL）

| 表 | 关键字段 | 说明 |
| --- | --- | --- |
| `users` | id, email, password_hash, **role(admin/member)**, status, event_seq | 用户（角色 + 事件序号游标） |
| `invitations` | email, role, token_hash, invited_by, expires_at | 管理员邀请成员 |
| `audit_logs` | actor_user_id, action, target, meta, ip | 审计日志 |
| `devices` / `sessions` | platform, revoked / refresh_token_hash | 设备与登录会话 |
| **`agents`** | id, **owner_user_id**, name, icon, description, system_prompt, tone, opening, visibility(private/team/system), default_model_id, params(jsonb), tool_allowlist(text[]), kb_connector_ids(uuid[]), enabled | **智能体（v0.5 新增）** |
| **`skills`** | id, **owner_user_id**, name, description, system_prompt, tool_allowlist, kb_connector_ids, model_id, visibility, enabled | **技能包（v0.5 新增）** |
| **`agent_skills`** | agent_id, skill_id | 智能体↔技能（v0.5 新增） |
| **`user_agent_favorites`** | (user_id, agent_id) | 智能体收藏（v0.6 新增，按收藏人隔离，含系统智能体） |
| `conversations` | id, user_id, **agent_id**, title, model_id, updated_at | 会话（**v0.5 增加 agent_id**） |
| `messages` | conversation_id, user_id, role, content, **metadata(jsonb)**, seq | 消息（会话内序号；metadata 存来源引用/reply_to 等） |
| `event_log` | user_id, type, payload, seq, delivered_at | 事件日志（Outbox，用户内全局 seq） |
| `tasks` / `tool_runs` | status, progress / tool_name, args, result | 长任务 / 工具调用 |
| `memories` | user_id, kind, content, embedding | 长期记忆（向量） |
| `model_providers` / `models` / `model_bindings` | owner_user_id / capabilities / purpose | 多模型管理（每用户） |
| `knowledge_connectors` | scope='system', created_by, type, endpoint(可空), credentials_enc, visibility, enabled | 外置知识库连接器（管理员） |
| `idempotency_keys` | (user_id, key), request_hash, expires_at | 幂等（24h） |
| `usage_records` | user_id, model_id, purpose, prompt_tokens, completion_tokens, cost | 用量明细（物化视图汇总） |

### 10.2 存储分工

- **PostgreSQL**：业务 + 事件日志 + 记忆向量（pgvector）+ 模型/连接器/智能体配置。
- **Redis**：缓存、Pub/Sub、队列、在线状态、限流。
- **对象存储（MinIO/OSS）**：文件、附件、导出。
- **外部**：LLM Provider（每用户）、知识库平台（RAGFlow，管理员）。

---

## 11. API 与通信契约

> 详见 `contracts/openapi.yaml`（v0.4）与 `contracts/events.schema.json`；v0.5 需补 agents/skills 相关接口（见 §17.2）。

### 11.1 REST（按域概要）

| 域 | 路径 | 说明 | 权限 |
| --- | --- | --- | --- |
| Auth | `POST /v1/auth/login`、`/v1/auth/refresh` | 登录/刷新（轮换） | 公开 |
| Me/Devices | `GET /v1/me`、`GET /v1/devices`、`DELETE /v1/devices/{id}` | 用户/设备 | 登录 |
| **Agents** | `GET/POST /v1/agents`、`GET/PATCH/DELETE /v1/agents/{id}` | **多智能体 CRUD** | 登录 |
| **Skills** | `GET/POST /v1/skills`、`PATCH/DELETE /v1/skills/{id}` | **技能包 CRUD** | 登录 |
| Conversations | `GET/POST /v1/conversations`、`POST .../messages`（含 `Idempotency-Key`） | 会话/消息 | 登录 |
| Providers/Models | `/v1/providers`、`/v1/models`、`/v1/model-bindings`、`.../test` | 每用户模型管理 | 登录 |
| Knowledge | `GET /v1/knowledge-bases`、`POST /v1/knowledge/retrieve` | 使用管理员开放的知识库 | 登录 |
| Admin | `/v1/admin/users`、`/invitations`、`/knowledge-connectors`、`/audit-logs` | 成员/邀请/连接器/审计 | **admin** |

### 11.2 WebSocket（实时事件流）

- 端点：`wss://<host>/v1/stream?token=<jwt>&cursor=<last_seen_seq>`
- 客户端 → 服务端：`ping`、`ack {seq}`、`cancel {conversation_id}`
- 服务端 → 客户端：见 §8.2 事件表（遵循 `events.schema.json`）。

### 11.3 契约驱动

- `contracts/openapi.yaml` + `contracts/events.schema.json` 为唯一事实源；CI 校验并生成 `api-client-ts` / `api-client-swift`。

---

## 12. 部署架构（Linux）

### 12.1 开发/个人（当前，低配 2C2G）

按 `docs/environments/01-中枢服务器-Linux.md` **§9 低配模式**：swap 2G；PG(768M/CPU1.0) + Redis(256M/0.5) 容器限资源；uvicorn **单 worker**；跳过 Nginx；RAGFlow 外置；模型走云端 API；日志轮转与磁盘预算管控。

### 12.2 团队/生产（~100 并发）

```
nginx (TLS + WS 升级 + 限流) ─ api(FastAPI 多副本) ─ agent-worker ─ celery-worker
                                postgres(主从+PgBouncer+RLS)  redis(哨兵)
                                minio(可选)   ── 外部: LLM Provider / RAGFlow ──
```

- 可观测：Prometheus + Grafana + Loki；CI/CD：GitHub Actions（lint/类型/单测/镜像扫描/部署）。

---

## 13. 安全与权限

### 13.1 通用安全

- **登录（已确认）**：MVP **仅邮箱+密码**（Argon2）；暂不接第三方/OAuth；若后续上架且新增第三方登录，再按 Apple 规则补 Sign in with Apple。
- **JWT**：短效 access + refresh **轮换 + 复用检测**；设备级令牌可单独吊销、远程登出。
- **传输**：全链路 TLS（HTTPS/WSS）+ HSTS。
- **数据**：模型/连接器密钥**加密存储、永不回显**；日志脱敏。
- **工具执行**：沙箱隔离 + 资源/网络限制 + 审计。

### 13.2 Web 端分层防护（防攻击数据库/网站）

- **网络**：只暴露 443/80；PG/Redis/MinIO 仅内网（127.0.0.1）；WAF（可选）+ Nginx `limit_req/limit_conn`；镜像/依赖扫描。
- **认证**：短效 token + 轮换；登录防爆破（失败锁定 + 可选验证码）；异常登录告警。
- **授权**：所有 API 强制 `user_id` 过滤 + **RLS 兜底**；对象存储短时预签名 URL；管理接口二次校验角色。
- **注入**：全程 SQLAlchemy 参数化、禁拼 SQL；应用 DB 账号最小权限；Pydantic 严格校验；上传白名单+病毒扫描；命令执行白名单/沙箱。
- **XSS/CSRF**：输出转义、Markdown 白名单 sanitize、严格 CSP；API 用 `Authorization` 头为主。
- **防刷/DDoS**：IP/用户/设备令牌桶限流；WS 连接与消息频率上限；请求体大小/超时限制。
- **数据库专项**：不公网暴露、连接 SSL、最小权限、备份加密 + 恢复演练、慢查询与异常访问审计。
- **监控**：异常登录/越权/5xx/慢查询/异常流量告警。

### 13.3 角色与权限（RBAC）

| 能力 | 管理员 | 成员 |
| --- | :---: | :---: |
| 邀请/禁用/删除成员、变更角色 | ✅ | ❌ |
| 系统智能体/系统 Skill 发布 | ✅ | ❌ |
| 知识库连接器（增删改 + 密钥 + 测试） | ✅ | ❌ |
| 使用开放知识库检索 | ✅ | ✅（只读） |
| 查看审计/系统用量 | ✅ | ❌ |
| 自建智能体/Skill（私有或团队共享） | ✅ | ✅ |
| 配置自己的模型 provider/密钥/绑定 | ✅ | ✅ |
| 对话/会话/记忆/设备（自己） | ✅ | ✅ |
| 查看/管理他人的会话与记忆 | ❌（除审计需要，且脱敏） | ❌ |

- 服务端强制校验（`require_user`/`require_admin`）；管理员也不能看成员模型密钥明文。
- **初始管理员（已确认）**：`allroad admin init` 初始化脚本（一次性、防重复、可审计）。

---

## 14. 工程目录结构（Monorepo）

```
AllRoad/
├── AllRoad-产品与技术方案.md     # 本文档
├── contracts/                    # 单一契约源
│   ├── openapi.yaml              # REST 契约（v0.4，待补 agents/skills）
│   ├── events.schema.json        # 事件契约
│   └── schema.sql                # DDL（v0.4，待补 agents/skills/agent_skills、conversations.agent_id）
├── backend/                      # Python：网关 + Agent（Epic A 已完成）
│   ├── app/                      # FastAPI（路由/鉴权/RBAC/WS）
│   ├── agent/                    # LangGraph 编排、多智能体、Skill、工具、记忆
│   │   ├── router/               # 多模型管理 / Model Router
│   │   └── connectors/           # 知识库连接器（RagflowAdapter 等）
│   ├── models/                   # SQLAlchemy 模型
│   ├── migrations/               # Alembic（0001 初始 schema 已生成）
│   └── tests/
├── apps/
│   ├── web/                      # Next.js + TS（含 PWA，覆盖 Mac）
│   ├── cli/                      # Node/TS CLI（oclif）
│   └── ios/                      # SwiftUI（仅 iPhone，M5）
├── packages/
│   ├── api-client-ts/            # 契约生成 TS SDK
│   └── api-client-swift/         # 契约生成 Swift SDK
├── deploy/                       # docker-compose / k8s / nginx / 服务器脚本
└── docs/                         # 方案、契约设计、环境、M1 拆解、UI 原型
```

---

## 15. 里程碑与迭代规划

| 里程碑 | 目标 | 交付物 |
| --- | --- | --- |
| **M0 需求与架构** | 文档/契约/环境/原型定稿 | 本文档 v0.5 + 契约 + 环境文档 + UI 原型 |
| **M1 中枢 MVP** | FastAPI 网关 + LangGraph Agent + 认证/RBAC + 会话消息 + 同步 + 多模型 | 可对话后端（Epic A ✅ 已完成） |
| **M2 Web 端 MVP** | Next.js 前端（含 PWA 基础） | 多智能体/会话/流式/模型切换 |
| **M3 多端实时同步** | WS + Outbox + 离线回放 | Web/CLI 多端实时一致 |
| **M4 CLI** | oclif CLI | agent/chat/task/管道 |
| **M5 iPhone 客户端** | SwiftUI **仅 iPhone**（Mac 用 Web/PWA，已定案） | 对话+同步+推送 |
| **M6 工具与知识库与 Skill** | MCP 工具 + RAGFlow 连接器 + Skill 完善 | 外置知识问答 + 技能包 |
| **M7 生产化** | 安全加固、可观测、部署 | 稳定支撑 ~100 并发 |

> M1 详细拆解见 `docs/M1-任务拆解.md`（Epic A 已完成并验证 `/healthz` ok；Epic B 迁移文件已生成待服务器执行；当前代码暂停，待界面定稿）。

---

## 16. 风险与挑战

| 风险 | 影响 | 应对 |
| --- | --- | --- |
| ~100 并发与上游限流 | 高峰排队/失败 | 队列 + 并发闸门 + 每用户多 provider/key + 限流 |
| 多端一致性与离线冲突 | 数据错乱 | 服务端定序 + Outbox + 事件回放；可编辑对象 LWW |
| 权限越权 | 数据泄露 | RBAC + `user_id` 过滤 + RLS + 管理接口强校验 + 审计 |
| Web 攻击面 | 泄露/瘫痪 | §13.2 分层防护 |
| 契约漂移（含 v0.5 智能体/Skill 变更） | 多端不一致 | 契约先行 + 自动生成 SDK + CI 校验 |
| 外部知识库稳定性 | 检索失败 | 连接器健康检查 + 超时降级 |
| 多模型/连接器密钥安全 | 密钥泄露 | 加密存储、不回显、按归属隔离 |
| Skill/智能体组合复杂度 | 行为难预期 | 配置校验（绑定存在性/权限）+ 事件可观测 |
| 2C2G 开发机资源 | OOM | 低配模式（§12.1）：限内存/CPU、单 worker、swap |
| 自托管运维 | 门槛高 | Compose 一键部署 + 文档 + 可观测 |

---

## 17. 已确认决策与待确认事项

### 17.1 已确认决策（D 系列）

| 项 | 决策 |
| --- | --- |
| 名称/定位 | AllRoad（全域通途）；多智能体通用助手，小团队 |
| 规模/角色 | ~100 人；管理员/成员 RBAC |
| 多端/同步 | Web/CLI/iPhone/**Mac(Web/PWA)** + 中枢；同账号同会话同记忆、实时接力 |
| 技术栈 | Python(FastAPI+LangGraph) / TS(Next.js+oclif) / SwiftUI(仅 iPhone) |
| 数据/同步 | PG16+pgvector、Redis、Outbox+WS+游标回放、RLS、Alembic |
| 多模型 | 每用户自配、多 provider、切换、按功能绑定；OpenAI 兼容 |
| 知识库 | 外接 RAGFlow（地址预留）；连接器密钥归管理员，成员只读 |
| 登录 | 仅邮箱+密码（暂无第三方） |
| 初始管理员 | 初始化脚本 `allroad admin init` |
| Apple 分发 | iPhone 仅自用（TestFlight/签名），后续可能上架 |
| **Agent 内核（D17）** | **自研 LangGraph 编排 + 可插拔工具**；开源 agent 经 MCP 作工具接入 |
| **Skill（D18）** | **纳入**：管理员系统模板 + 成员自建；独立资源被智能体选择 |
| **多智能体（D21）** | 一等公民：每用户自建（私有/团队）+ 管理员发系统智能体 |
| **Mac（D22，2026-12 定案）** | **不做原生 App，Web/PWA 覆盖**；M5 仅 iPhone；将来可补极轻菜单栏小工具 |
| 部署 | 121.40.40.75 低配开发；生产 4C8G+ |
| 交付 | 本地生成文件 → git push → 服务器 pull 执行 |

### 17.2 契约同步状态（v0.6，2026-12-08 原型-契约对齐后）

1. ✅ `contracts/schema.sql` v0.6：`agents`、`skills`、`agent_skills`、`user_agent_favorites` 表；`conversations.agent_id`；`messages.metadata`（来源引用/reply_to）；RLS 读写分离 + 收藏策略（22 业务表 / 19 策略）。
2. ✅ `contracts/openapi.yaml` v0.6：Agents/Skills 域；`/v1/auth/register`（邀请注册）；消息 regenerate/reply_to；Tasks 域；`/v1/admin/usage`；智能体收藏；`?q=`/`?agent_id=` 过滤（35 paths / 40 schemas）。
3. ✅ `contracts/events.schema.json`：Message 增 `metadata`。
4. ⏳ `docs/M1-任务拆解.md`：补 Agents/Skills/Tasks 相关任务（Epic C 编码启动前）。
5. ⏳ RAGFlow 实际地址/版本（部署后由管理员配置）。
6. ✅ 用户自助改密：`PUT /v1/me/password`（验证当前密码后更新，并使该用户其他设备 refresh 失效）。
7. 后置（M2+）：通知持久化、平台设置存储、忘记密码（未登录找回；M1 由管理员重置兜底）。

---

## 附：命名与一句话总结

> **AllRoad —— 条条大路，皆通你的智能体。**
> 一个 Linux 中枢（Python/FastAPI + LangGraph 为大脑、单一 Agent 内核）、三端原生接入 + Mac PWA（Web/Next.js、CLI/Node-TS、iPhone/SwiftUI）、**多智能体 + Skill + 每用户多模型 + 管理员统一 RAGFlow 知识库**、以「事件驱动 + 契约先行」实现多端实时同步与上下文连续的自托管 AI 助手平台。