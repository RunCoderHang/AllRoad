# 02 · 本地开发机（macOS）环境准备

> 版本：v0.4 ｜ 日期：2026-11-30
> 适用：在 macOS 上开发 Web / CLI / 后端。**本分册自包含，可单独交给 Agent 执行。**
> 目标机器示例：用户 `hang`，主机 `heziyunmacbook3`，Shell 为 `zsh + oh-my-zsh`。
> 网络提示：本机访问 **GitHub / git 经常超时**，下文安装步骤均给出国内镜像或 `brew` 备选；执行时请设置超时与重试。

---

## 0. 前置检查

```bash
sw_vers                      # macOS 版本（建议 13+）
uname -m                     # arm64(Apple Silicon) 或 x86_64
df -h /                      # 可用磁盘（建议 ≥ 30G）
command -v brew && brew --version || echo "brew 未安装"
```

- 内存建议 16G 起（Apple 端开发尤其）。
- 若为 Apple Silicon，注意部分二进制选择 arm64 版本。

---

## 1. Homebrew（包管理器基座）

```bash
# 已安装则跳过
command -v brew >/dev/null 2>&1 || /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
# 若 GitHub 超时，改用国内镜像脚本：
# /bin/bash -c "$(curl -fsSL https://gitee.com/cunkai/HomebrewCN/raw/master/Homebrew.sh)"

brew --version
```

> Apple Silicon 默认路径 `/opt/homebrew`，Intel 为 `/usr/local`。
> 若 `brew` 不在 PATH，按安装提示把 `eval "$(/opt/homebrew/bin/brew shellenv)"` 写入 `~/.zprofile`。

### 基础工具

```bash
brew install git curl jq wget
git --version
```

---

## 2. 数据服务（PostgreSQL 16 + pgvector、Redis）

### 方式 A：Homebrew（本地首选）

```bash
brew install postgresql@16 pgvector redis

# 启动后台服务
brew services start postgresql@16
brew services start redis

# 创建数据库 + 开启向量扩展
createdb allroad
psql allroad -c "CREATE EXTENSION IF NOT EXISTS vector;"

# 验证
psql allroad -c "SELECT extversion FROM pg_extension WHERE extname='vector';"   # >= 0.7
redis-cli ping                                                                    # PONG
```

> `brew install pgvector` 需要 `postgresql@16` 已安装（扩展需匹配 PG 主版本）。
> 若遇扩展路径/版本不匹配，改用方式 B（Docker 更省心）。

### 方式 B：Docker Desktop（备选，最省心）

```bash
brew install --cask docker    # 启动 Docker Desktop 后再执行：
docker run -d --name allroad-pg -p 127.0.0.1:5432:5432 \
  -e POSTGRES_USER=allroad -e POSTGRES_PASSWORD='<强密码>' -e POSTGRES_DB=allroad \
  pgvector/pgvector:pg16
docker run -d --name allroad-redis -p 127.0.0.1:6379:6379 redis:7-alpine

docker exec -it allroad-pg psql -U allroad -d allroad -c "CREATE EXTENSION IF NOT EXISTS vector;"
docker exec -it allroad-redis redis-cli ping
```

> 国内拉取镜像慢，可在 Docker Desktop → Settings → Docker Engine 配 `registry-mirrors`。

---

## 3. Python 3.12 + uv（后端运行时）

```bash
# 方式 A：brew
brew install python@3.12 uv

# 方式 B：uv 官方脚本（若网络可达）
# curl -LsSf https://astral.sh/uv/install.sh | sh

uv python install 3.12
uv --version
uv python list | grep 3.12
```

> `uv` 安装脚本若把可执行文件放到 `~/.local/bin` 或 `~/.cargo/bin`，需确认该目录在 PATH 中。

---

## 4. Node.js 22 + pnpm（前端 / CLI 运行时）

```bash
# 方式 A（推荐，macOS 用 brew，规避 GitHub 超时）
brew install node@22
# 若需要在多个版本间切换，用 nvm：
#   brew install nvm 然后按提示在 ~/.zshrc 配置 NVM_DIR

# 方式 B：nvm 官方脚本（GitHub，可能超时）
# curl -o- https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.1/install.sh | bash && nvm install 22

# 启用 pnpm（Corepack 随 Node）
corepack enable
corepack prepare pnpm@9 --activate

node --version    # v22.x
pnpm --version    # 9.x
```

### 国内镜像加速（可选）

```bash
npm config set registry https://registry.npmmirror.com
pnpm config set registry https://registry.npmmirror.com
```

---

## 5. zsh 环境配置说明（重要，用户为 zsh + oh-my-zsh）

> 本机 Shell 是 `zsh + oh-my-zsh`，所有 PATH / 初始化变量应写入 **`~/.zshrc`**（不是 `.bashrc`），写入后执行 `source ~/.zshrc` 或新开终端生效。

常见需要加入 `~/.zshrc` 的行（按实际安装情况）：

```bash
# Homebrew（Apple Silicon 示例）
eval "$(/opt/homebrew/bin/brew shellenv)"

# uv / Python 用户级 bin（若 uv 安装到 ~/.local/bin）
export PATH="$HOME/.local/bin:$PATH"

# nvm（若使用 nvm）
export NVM_DIR="$HOME/.nvm"
[ -s "$(brew --prefix nvm 2>/dev/null)/nvm.sh" ] && . "$(brew --prefix nvm 2>/dev/null)/nvm.sh"
```

- 修改后验证：`echo $PATH`、`which python3`、`which node`。
- oh-my-zsh 自定义插件在 `~/.oh-my-zsh/custom/plugins`，与本环境安装无关，无需改动。

---

## 6. 本地配置（.env）

在项目 `deploy/`（或 `backend/`）下创建 `.env`，参考 `docs/ENV-SETUP.md` §3 模板；本机数据库连接示例：

```dotenv
DATABASE_URL=postgresql+psycopg://allroad:<强密码>@127.0.0.1:5432/allroad
REDIS_URL=redis://127.0.0.1:6379/0
```

---

## 7. 验证清单（全过 = 本地就绪）

| 检查 | 命令 | 期望 |
| --- | --- | --- |
| Homebrew | `brew --version` | 正常输出版本 |
| Git | `git --version` | ≥ 2.34 |
| PostgreSQL | `pg_isready` | accepting connections |
| pgvector | `psql allroad -c "SELECT extversion FROM pg_extension WHERE extname='vector';"` | ≥ 0.7 |
| Redis | `redis-cli ping` | PONG |
| Python | `uv run python --version` | 3.12.x |
| Node | `node --version` | v22.x |
| pnpm | `pnpm --version` | 9.x |

---

## 8. 给 Agent 的执行约定（macOS 专用）

1. **幂等**：`brew list <pkg> >/dev/null 2>&1 || brew install <pkg>`；服务用 `brew services list` 判断是否已启动。
2. **避免 sudo**：Homebrew 无需 sudo；勿对 brew 目录用 sudo。
3. **网络**：优先 `brew`（走镜像），避免直接 `curl` GitHub；npm/pnpm 配 npmmirror。
4. **zsh 生效**：改 `~/.zshrc` 后 `source ~/.zshrc`，并向用户说明新增行用途（用户希望有基础解释）。
5. **失败处理**：`brew` 报锁冲突先 `brew doctor`；端口占用用 `lsof -i :<port>` 排查。
6. **验证优先**：完成每阶段跑第 7 节对应验证。
