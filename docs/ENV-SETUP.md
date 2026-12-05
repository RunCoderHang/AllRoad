# AllRoad · 环境准备（总览与索引）

> 版本：v0.5 ｜ 日期：2026-11-30
> 本文件是**总览与索引**；具体安装步骤按环境拆分为独立分册，可分别交给不同 Agent 执行。
> 网络提示：目标环境访问 GitHub 可能超时，各分册均给出国内镜像/备选方案，执行时请设置超时与重试。
>
> **v0.5 变更**：针对个人开发机（Ubuntu 24.04 Server / 2C2G / 40G）补充「低配模式」指引——2C2G 见 01 分册 **§9**，生产 ≥4C8G 用主流程。

---

## 1. 环境矩阵（按环境查看对应分册）

| 环境 | 典型机器 | 作用 | 分册 |
| --- | --- | --- | --- |
| **中枢服务器** | Linux（Ubuntu 22.04/24.04）。**本机：2C2G 个人开发** | 后端 API、Agent、数据库、同步网关 | [01-中枢服务器（Linux）](environments/01-中枢服务器-Linux.md)（**2C2G 走 §9 低配**） |
| **本地开发机** | macOS | 前端 / CLI / 后端本地开发调试 | [02-本地开发机（macOS）](environments/02-本地开发机-macOS.md) |
| **Apple 端开发** | macOS | 构建 iOS / macOS App | [03-Apple 端开发（macOS）](environments/03-Apple端开发-macOS.md) |

> 三份分册各自**自包含**：均含该环境的组件清单、安装命令、验证方式、失败处理，可单独移交执行。

---

## 2. 组件总览与版本基线

| 组件 | 版本基线 | 用途 | 中枢 | 本地 | Apple |
| --- | --- | --- | :---: | :---: | :---: |
| Git | ≥ 2.34 | 版本管理 | ✅ | ✅ | ✅ |
| Docker Engine / Compose | ≥ 27 / v2 | 容器运行时 | ✅ | 可选 | ❌ |
| PostgreSQL | 16 | 主数据库 | ✅ | ✅ | ❌ |
| pgvector | ≥ 0.7 | 向量扩展 | ✅ | ✅ | ❌ |
| Redis | 7 | 缓存/队列/PubSub | ✅ | ✅ | ❌ |
| Nginx / Caddy | ≥1.24 / 2 | TLS、反代、WS | 生产用 | 可选 | ❌ |
| Python | 3.12 | 后端运行时 | ✅ | ✅ | ❌ |
| uv | 最新 | Python 包管理 | 可选 | ✅ | ❌ |
| Node.js | 22 LTS（或 20） | Web/CLI 运行时 | 可选 | ✅ | ❌ |
| pnpm | 9 | 前端/CLI 包管理 | 可选 | ✅ | ❌ |
| Xcode | ≥ 15 | iOS/macOS 构建 | ❌ | ❌ | ✅ |
| Swift | 5.9（随 Xcode） | Apple 端语言 | ❌ | ❌ | ✅ |

### 资源建议

- **生产中枢**：最小 4C / 8G / 50G SSD；**目标 ~100 并发推荐 8C / 16G / 100G SSD + 独立数据库机**。
- **个人开发（本机 2C2G Server）**：使用「**低配模式**」（见 [01 §9](environments/01-中枢服务器-Linux.md)）——swap 2G 兜底、各服务限内存/CPU、uvicorn 单 worker、**RAGFlow 外置**、**模型全部走云端 API**、日志轮转。
- macOS 开发：建议 16G 内存起；Xcode 需 30G+ 磁盘。

### 端口占用

| 端口 | 服务 | 暴露建议 |
| --- | --- | --- |
| 8000 | 后端 API | 仅内网 / 经 Nginx |
| 5432 | PostgreSQL | 仅 127.0.0.1 / 内网 |
| 6379 | Redis | 仅 127.0.0.1 / 内网 |
| 80 / 443 | Nginx（含 WSS） | 公网（生产） |
| 9000 | MinIO（可选） | 内网 |

---

## 3. 环境变量模板（共用）

> 在 `deploy/` 下创建 `.env`（**不要提交仓库**）。占位模板，实际值请替换：

```dotenv
DATABASE_URL=postgresql+psycopg://allroad:<强密码>@127.0.0.1:5432/allroad
REDIS_URL=redis://127.0.0.1:6379/0
JWT_SECRET=<随机32+字节>
JWT_REFRESH_SECRET=<随机32+字节>
ENCRYPTION_KEY=<AES-256 的 32 字节 base64，用于 *_enc 字段>
ALLROAD_ADMIN_EMAIL=admin@example.com
ALLROAD_ADMIN_PASSWORD=<初始强密码>
LOG_LEVEL=info
CORS_ORIGINS=https://app.example.com
```

- 生成随机密钥：`openssl rand -base64 32`。

---

## 4. 给所有自动化 Agent 的通用执行约定

1. **幂等**：先探测再安装，如 `command -v docker >/dev/null 2>&1 || <安装>`；已存在则跳过并记录。
2. **超时/重试**：网络命令加超时（如 `timeout 120 ...`）与重试；GitHub 失败优先切镜像源。
3. **先探测规格再选路径**：先确认内存/CPU/是否桌面版/Docker 来源，2C2G 走低配分支（01 §9），≥4C8G 走主流程。
4. **安全**：数据库端口只绑 `127.0.0.1`，不对外；`.env` 不入库、日志不打印密钥。
5. **验证优先**：每阶段结束跑对应验证命令，失败即停并报告「阶段号 + 命令 + 错误输出」。
6. **不预置业务代码**：本阶段只装环境；应用代码/迁移在后续里程碑进行。
7. **失败回滚**：容器失败可 `docker rm -f <name>` 重来；apt 失败先 `apt-get -f install`。

---

## 5. 安装顺序速记

| 环境 | 顺序 |
| --- | --- |
| 中枢-低配（**本机 2C2G**） | 基础工具 → Docker(已装仅校验 compose) → 系统 `python3 -m venv` → **§9 低配数据服务(限内存/CPU + swap)** → §9.7 验证（**跳过 Nginx**） |
| 中枢-生产（≥4C8G） | 基础工具 → Docker(+镜像加速) → PG/pgvector + Redis → Python+uv → Nginx/Caddy → .env → 验证 |
| 本地（macOS） | Homebrew → 基础工具 → PG/pgvector + Redis → Python+uv → Node+pnpm → .env → 验证 |
| Apple（macOS） | Command Line Tools → Xcode → Swift/模拟器 → (可选)openapi-generator → 账号/分发 → 验证 |
