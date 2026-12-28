# AllRoad · 全域通途

> 单人自托管、多端一体的多智能体个人 AI 助手 —— *Every road leads to your agent.*

- 产品/技术方案：[`AllRoad-产品与技术方案.md`](AllRoad-产品与技术方案.md)
- 设计契约：[`contracts/schema.sql`](contracts/schema.sql) · [`contracts/openapi.yaml`](contracts/openapi.yaml) · [`contracts/events.schema.json`](contracts/events.schema.json)
- 设计说明：[`docs/DESIGN-数据模型与接口契约.md`](docs/DESIGN-数据模型与接口契约.md) · [`docs/M1-任务拆解.md`](docs/M1-任务拆解.md) · [`docs/备份与恢复.md`](docs/备份与恢复.md) · [`docs/CI与监控巡检.md`](docs/CI与监控巡检.md)
- 环境准备：[`docs/ENV-SETUP.md`](docs/ENV-SETUP.md)（中枢 Linux 2C2G 走 01 分册 §9 低配模式）
- UI 原型：[`docs/design/prototype-v12.html`](docs/design/prototype-v12.html)

## 目录

```
contracts/   DDL / OpenAPI / 事件 Schema（契约先行）
backend/     FastAPI 中枢：app/、migrations/、tests/
apps/web/    Next.js Web 前端（静态导出；含 Mac PWA manifest）
apps/cli/    Node ESM 命令行客户端（零依赖，登录/智能体/定时任务/同步/流式对话）
apps/ios/    iPhone SwiftUI 客户端（登录/TOTP、会话、流式聊天、智能体、定时任务、记忆）
deploy/      服务器端脚本：A 装依赖+自检、B 迁移、C~G 冒烟验收、nginx 配置、systemd 单元、web 部署
docs/        方案、任务拆解、环境分册、原型
```

## Web 前端（M2）

`apps/web`：Next.js 14（App Router + TypeScript，静态导出 `output: 'export'`），无额外 UI 依赖。

- 页面/能力：首次初始化与登录（用户名+密码）、会话侧栏（分页/按日期分组/重命名/⌘K 本地搜索、首条消息后自动生成标题）、流式对话（WS `message.delta` / `message.created` / `agent.status`、重新生成、模型与智能体切换）、智能体管理（CRUD/收藏/示例/技能与知识库关联/工具勾选/简介与提示词 AI 优化/默认模型与温度/开始对话）、长期记忆管理（列表/搜索/增删改）、技能管理（CRUD/示例/工具白名单/知识库关联/默认模型）、模型管理（供应商/模型/功能绑定/连通性测试）、用量与成本（日期范围汇总与按天/模型明细）、定时任务（间隔/每天/每周/Cron、立即运行、运行历史）、设备与同步（远程登出）、个人设置（改密/主题）、知识库占位页、深/浅主题、移动端侧栏抽屉。
- 本地开发：`cd apps/web && npm install && npm run dev`（默认 `http://127.0.0.1:3000`；接口默认同源 `/v1`，可用 `NEXT_PUBLIC_API_BASE` 覆盖）。
- 构建与部署：`bash deploy/web-deploy.sh`（构建 → 上传 `apps/web/out` → 重载 nginx）。
- nginx 配置：
  - `deploy/nginx-allroad-ssl.conf`（当前线上）：HTTPS 双入口（`aishawn.cn` / `www.aishawn.cn` 使用 Let's Encrypt 证书 `/etc/letsencrypt/live/aishawn.cn/`；`121.40.40.75` 使用自签 IP 证书 `/etc/nginx/ssl/allroad-ip.crt` 作为备用入口），80 端口 301 跳转 HTTPS 并保留 ACME 校验路径；公共 location 见 `deploy/nginx-allroad-common.conf`。
  - `deploy/nginx-allroad.conf`：纯 HTTP 备用配置。
- 域名与备案注意：服务器位于阿里云中国内地节点，未备案域名在公网会被阿里云拦截（HTTP 返回 403 Beaver、HTTPS SNI 连接被断开），需完成 ICP 备案后域名入口才可公网访问；备案前可使用 `https://121.40.40.75/`（自签证书需浏览器确认一次）。
- 证书续期：`certbot.timer` 已启用，续期后通过 `/etc/letsencrypt/renewal-hooks/deploy/reload-nginx.sh` 自动重载 nginx；如 HTTP-01 因备案拦截失败，可改用 DNS-01（阿里云 DNS TXT 记录）续期。
- Token 模式：HTTPS 页面自动启用 Cookie 模式（refresh_token 存 HttpOnly/Secure/SameSite=Strict Cookie，access_token 仅存内存）；HTTP 环境回退 Bearer localStorage 兼容模式。

## 工具与 MCP（M6）

- 内置工具：`get_current_time`（时区时间）、`calc`（安全数学计算）、`kb_retrieve`（检索已关联知识库）。
- 外部工具：在「MCP 工具」页接入 Model Context Protocol 服务（stdio 本地命令或 Streamable HTTP 端点），测试连通性后在「智能体」编辑页勾选对应工具（名称形如 `mcp__<server>__<tool>`）。
- 工具调用循环：最多 4 轮「模型请求工具 → 执行 → 结果回填 → 继续生成」，单次工具超时 15 秒；每次调用写入 `tool_runs` 审计表，助手消息 `metadata.tools` 记录调用摘要，前端显示 `🔧 工具名` 徽章。
- 安全提示：stdio 类型的 MCP 命令在中枢服务器上以服务账号运行，请只接入可信服务；MCP 环境变量/请求头、知识库 API Key 均加密存储。

## 技能（Skill · M6）

- 技能是可复用能力包：规则提示词 + 示例对话 + 工具白名单 + 知识库连接器 + 可选默认模型；在「技能」页创建后，在「智能体」编辑页勾选关联。
- 运行时生效（仅 `enabled=true` 的技能，按技能创建时间升序）：
  - **提示词与示例**：以「## 技能：名称」段落追加到系统提示词（智能体人设之后、知识库/长期记忆之前），示例按 `order` 升序且跳过停用示例。
  - **工具白名单**：收窄智能体可用工具——多个技能都声明白名单时取并集，再与智能体已勾选的工具取交集（技能不能授予智能体未勾选的工具）；所有技能都留空表示不限制。
  - **知识库连接器**：并入智能体的检索范围（上下文自动检索与 `kb_retrieve` 工具共用）。
  - **默认模型**：仅作兜底——用户消息指定 > 会话模型 > 智能体默认模型 > 首个声明模型的技能 > 系统默认。
  - 助手消息 `metadata.skills` 记录本次生效技能（`[{id,name}]`），Web 端显示「🧩 技能名」徽章。
- 验收：`SMOKE_USER=allroad SMOKE_PASS='***' bash deploy/sprint3-A-verify.sh`。

## iOS 客户端（M5 · SwiftUI）

`apps/ios`：原生 iPhone 客户端（Xcode 14.3+，iOS 16+），包含登录（含 TOTP）、按日期分组会话、WebSocket 流式聊天（停止生成 + 轮询兜底）、智能体、定时任务（启停/立即运行/运行历史）、长期记忆与设置。令牌存 Keychain，IP 直连自签证书自动信任，域名 + 正式证书走系统严格校验。

```bash
cd apps/ios
open AllRoad.xcodeproj        # 或 xcodegen generate 重新生成
xcodebuild -project AllRoad.xcodeproj -scheme AllRoad \
  -destination 'generic/platform=iOS Simulator' -derivedDataPath /tmp/allroad-ios-dd \
  build-for-testing CODE_SIGNING_ALLOWED=NO
```

详见 [`apps/ios/README.md`](apps/ios/README.md)。

## 长期记忆（M2/M6 遗留）

- 记忆表 `memories`（已有 RLS）：记录用户身份背景（profile）、偏好习惯（preference）、项目约定（project）、其他事实（fact）。
- 检索注入：对话时按问题关键词/中文二元组匹配相关性，并兜底注入少量 profile/preference 记忆，拼入系统提示词；助手消息 `metadata.memory_count` 记录参考条数，前端显示「📌 记忆 N 条」徽章。
- 自动抽取：当用户消息包含「记住/我是/我的/我喜欢/以后/默认…」等提示词时，回复完成后后台调用模型抽取稳定信息并去重落库（不阻塞回复，失败仅记日志）；也可在 Web「记忆」页手动增删改查或调用 `POST /v1/memories/extract` 从会话提取。
- 当前不依赖 embedding 模型（供应商未提供），后续接入后可平滑替换为向量检索。

## 命令行客户端（M4）

`apps/cli`：零依赖 Node ESM（Node ≥ 20，推荐 22），提供 `login`、`status`、`agents list/use/create/delete`、`skills`、`task list/create/run/runs/enable/disable/delete`（支持 `--every 30m` / `--daily 09:00` / `--weekly 1,3,5@09:00` / `--cron "0 9 * * *"`）、`sync status/pull` 与 WebSocket 流式 `chat`（REPL 支持 `/new`、`/agent`、`/skills`、`/task`、`/sync`、`/history`）。

```bash
cd apps/cli && npm link            # 或 node bin/allroad.mjs --help
NODE_TLS_REJECT_UNAUTHORIZED=0 allroad login --url https://121.40.40.75 --username allroad --password '你的密码'
allroad chat --message "你好"
```

详见 [`apps/cli/README.md`](apps/cli/README.md)。凭据保存在 `~/.allroad/config.json`（0600），access token 过期自动刷新；登录上报 `platform=cli` 设备，可在 Web 端「设备与同步」查看与吊销。

## 后端本地运行（需 Python ≥ 3.11）

```bash
cd backend
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt        # 运行依赖 + 测试/lint 工具
cp .env.example .env                        # 按需填写 DATABASE_URL / REDIS_URL / 密钥
alembic upgrade head                        # 建表 + RLS（0001~0006）
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- 健康检查：`GET /healthz` → `{"db":"ok","redis":"ok"}`
- 首次初始化：`POST /v1/auth/bootstrap {"username","password"}`（仅首次成功，之后 409 `CONFLICT`）
- 登录：`POST /v1/auth/login {"username","password","remember_me","device_name","platform"}`
- 接口契约见 `contracts/openapi.yaml`；错误统一为 `Error{code,message,details}`。

## CI 与监控巡检（M7）

- **CI**：`.github/workflows/ci.yml` —— 后端 `ruff/mypy/pytest`、前端 `typecheck/build`、CLI `node --test` 三个 job；本地可用 `bash deploy/ci-check.sh`（加 `--full` 含前端构建）复现同一门禁。
- **健康巡检**：`deploy/healthcheck.sh` + `allroad-healthcheck.timer`（每 15 分钟）检查 systemd 服务、`/healthz`、HTTPS 站点、前端产物、磁盘/内存、最近备份、证书到期、最近一小时 ERROR 日志、定时任务积压；异常按需通过 `/etc/allroad/health.env` 配置的 Webhook（wecom/dingtalk/feishu/generic）告警；报告写入 `/var/log/allroad-health.log`。
- 详见 [`docs/CI与监控巡检.md`](docs/CI与监控巡检.md)。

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
SMOKE_USER=allroad SMOKE_PASS='***' bash deploy/sprint1-G-verify.sh   # Epic G 冒烟验收（多模型 CRUD/绑定/fallback/regenerate）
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
- Providers：`GET/POST /v1/providers`、`PATCH/DELETE /v1/providers/{id}`、`POST /v1/providers/{id}/test`（密钥 AES-256-GCM 加密存储，只返回 `has_credentials`）
- Models：`GET/POST /v1/models`、`PATCH/DELETE /v1/models/{id}`、`GET /v1/models/available`
- ModelBindings：`GET/PUT /v1/model-bindings`（批量覆盖；`main` 绑定 + `fallback_ids` 组成模型链）
- Messages：`POST /v1/conversations/{id}/messages/{message_id}/regenerate`（移除旧助手消息并重新生成）
- 模型解析顺序：消息级 `model_id` 覆盖 → 会话 `model_id` → `model-bindings.main` → `fallback_ids` → `.env` 默认模型兜底；`LLM_ENABLED=false` 可整体关闭模型调用（验收隔离用）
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
