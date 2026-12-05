# 01 · 中枢服务器（Linux）环境准备

> 版本：v0.5 ｜ 日期：2026-11-30
> 适用：Ubuntu 22.04 / 24.04（Debian 12 类似）。中枢服务器：运行后端 API、Agent、数据库、同步网关。
> **本分册自包含，可单独交给 Agent 执行。**
> 网络提示：拉取 Docker 镜像、访问 GitHub 可能超时，已给出国内镜像方案；执行请设置超时与重试。
>
> **v0.5 修订（针对本机：Ubuntu 24.04 Server / x86_64 / 2C2G / 40G / Docker 28.4.0 apt 安装 / Python 3.12.3）**：
> - 在 §0 增加「按机器规格选择执行路径」；**2C2G 机器走 §9 低配模式，跳过 §3、§5**。
> - 增加 Server/GUI 与 Docker 来源探测（已确认：Server 无 GUI、Docker 为 apt docker-ce）。
> - §9 swap 改为 **2G**、新增 **CPU 限制**与**磁盘预算**、compose 片段补 `memswap_limit/cpus`。

---

## 0. 机器与前置检查

### 0.1 先判断执行路径（重要）

> **本机实况：Ubuntu 24.04 Server（无 GUI）、2 核、2G 内存、40G 盘（可用 ~22G）、Docker 28.4.0（apt docker-ce）、Python 3.12.3。**
>
> 按规格选择路径，**不要盲目从头顺序执行**：
>
> | 机器规格 | 执行路径 |
> | --- | --- |
> | **2C2G（本机，个人开发）** | **§1 → §2（已装则仅校验 compose）→ §4（可选，直接用系统 python3）→ §9**；**跳过 §3、§5**；用 §9.7 验证 |
> | ≥ 4C8G（团队/生产） | §1 → §2 → §3 → §4 → §5 → §6 → §7 |

### 0.2 基础探测

```bash
cat /etc/os-release        # 期望 Ubuntu 22.04/24.04
uname -m                   # x86_64 或 aarch64
nproc                      # CPU 核数（本机 2）
free -h                    # 内存（生产最小 8G；个人开发 2G 请走 §9）
df -h /                    # 磁盘（生产建议 ≥50G；本机 40G/可用约 22G）
sudo -v && echo "sudo OK"
```

### 0.3 是否为桌面版（2G 内存关键！）

```bash
systemctl get-default      # graphical.target = 有 GUI（吃内存）；multi-user.target = 无 GUI(Server)
dpkg -l 2>/dev/null | grep -q '^ii.*ubuntu-desktop' && echo "Desktop 版" || echo "Server 版（无桌面）"
```

> **本机已确认为 Server 版（无 GUI）**，2G 内存可全部留给服务。
> 若发现是 Desktop 版：先 `sudo systemctl set-default multi-user.target` 并重启，否则桌面会占用 0.8–1.2G 导致服务 OOM。

### 0.4 Docker 来源与 compose 探测

```bash
docker --version                     # 本机 28.4.0
command -v docker                    # apt 版通常在 /usr/bin/docker；snap 版在 /snap/bin/docker
snap list 2>/dev/null | grep -i docker || echo "非 snap 安装"
docker compose version               # 需 v2.x；缺失则见 §2.6
```

> **本机已确认 Docker 为 apt（docker-ce 官方源）安装。若已装则 §2 只需确认/补装 compose 插件，无需重装。**

---

## 1. 基础工具

```bash
sudo apt-get update
sudo apt-get install -y git curl ca-certificates make jq unzip htop ufw
git --version && curl --version | head -1
```

---

## 2. Docker Engine + Compose

> **本机已装 Docker 28.4.0（apt 版）**：跳过 2.1–2.4，直接执行 2.5 验证与 2.6 补 compose。
> **幂等原则**：`docker --version` 成功且为 apt 版 → 不再重装；若为 snap 版 → 先 `sudo snap remove docker` 再用本节 apt 方式（两者会冲突）。

### 2.5 验证（已装则直接跑）

```bash
docker --version
docker compose version        # 若报 "compose is not a docker command"，执行 2.6
docker info | grep -A3 "Registry Mirrors" || true
```

### 2.6 补装 Compose 插件（apt 版缺失时）

```bash
sudo apt-get update
sudo apt-get install -y docker-compose-plugin
docker compose version
```

### 2.1–2.4（仅「尚未安装 Docker」时执行，否则跳过）

```bash
# 2.1 卸载旧版本（报错可忽略）
sudo apt-get remove -y docker docker-engine docker.io containerd runc || true
# 2.2 依赖 + GPG + 软件源（国内把 download.docker.com 换成 mirrors.aliyun.com/docker-ce）
sudo apt-get update
sudo apt-get install -y ca-certificates curl gnupg
sudo install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
sudo chmod a+r /etc/apt/keyrings/docker.gpg
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
# 2.3 安装
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
# 2.4 免 sudo（重新登录生效）
sudo usermod -aG docker "$USER"
```

### 镜像加速（国内强烈建议）

```bash
sudo tee /etc/docker/daemon.json >/dev/null <<'JSON'
{
  "registry-mirrors": [
    "https://docker.m.daocloud.io",
    "https://mirror.ccs.tencentyun.com"
  ]
}
JSON
sudo systemctl daemon-reload && sudo systemctl restart docker
docker info | grep -A3 "Registry Mirrors"
```

---

## 3. 数据服务（PostgreSQL 16 + pgvector、Redis）—— **≥4C8G 生产主流程**

> ⚠️ **2C2G 机器请勿执行本节**！2C2G 必须用带内存/CPU 上限的方式，**直接使用 §9.3**，否则极易 OOM。
> 本节命令**未加内存限制**，仅适用于内存充裕（≥8G）的生产/团队环境。

### 方式 A：Docker（推荐，镜像自带 pgvector）

```bash
sudo mkdir -p /srv/allroad/{pgdata,redisdata} && sudo chown -R "$USER" /srv/allroad

# PostgreSQL 16 + pgvector
docker run -d --name allroad-pg --restart unless-stopped \
  -e POSTGRES_USER=allroad -e POSTGRES_PASSWORD='<强密码>' -e POSTGRES_DB=allroad \
  -p 127.0.0.1:5432:5432 -v /srv/allroad/pgdata:/var/lib/postgresql/data \
  pgvector/pgvector:pg16

# Redis 7
docker run -d --name allroad-redis --restart unless-stopped \
  -p 127.0.0.1:6379:6379 -v /srv/allroad/redisdata:/data \
  redis:7-alpine redis-server --appendonly yes

# 开启向量扩展 + 验证
docker exec -it allroad-pg psql -U allroad -d allroad -c "CREATE EXTENSION IF NOT EXISTS vector;"
docker exec -it allroad-pg psql -U allroad -d allroad -c "SELECT extversion FROM pg_extension WHERE extname='vector';"
docker exec -it allroad-redis redis-cli ping   # PONG
```

> 端口仅绑 `127.0.0.1`，不对外暴露。

### 方式 B：裸机安装（备选）

```bash
sudo apt-get install -y postgresql-16 postgresql-16-pgvector redis-server
sudo systemctl enable --now postgresql redis-server
sudo -u postgres psql -c "CREATE EXTENSION IF NOT EXISTS vector;" || echo "在目标库中启用"
```

---

## 4. Python 3.12（后端运行时）

> **本机系统已自带 Python 3.12.3（`python3`）**。个人开发**直接用系统 python3 建虚拟环境即可**，无需再装一套；`uv` 为可选项（仅在需要更快依赖管理时使用）。

```bash
# 方式 A（推荐，本机）：用系统 python3.12 建 venv
python3 --version                 # 期望 3.12.3
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -U pip

# 方式 B（可选）：uv（若需）
# curl -LsSf https://astral.sh/uv/install.sh | sh   # 网络受限备选：apt install pipx && pipx install uv
# uv python install 3.12 && uv --version
```

---

## 5. 反向代理（Nginx / Caddy — 生产 TLS + WebSocket）

> **个人开发（本机）可跳过本节**：本地直连 `http://127.0.0.1:8000` 即可，无需 Nginx/TLS。以下仅用于**需要公网 HTTPS 的生产环境**。

```bash
sudo apt-get install -y nginx
nginx -v
```

- Nginx 需配置：HTTP→HTTPS 跳转、TLS 证书、**WebSocket 升级**（透传 `Upgrade`/`Connection` 头）。
- 证书：Let's Encrypt（certbot）或 Caddy 自动签发（需公网域名）。

---

## 6. 配置（.env）与安全基线

```bash
# 在 deploy/ 下创建 .env（参考 docs/ENV-SETUP.md §3），属主仅部署用户
chmod 600 deploy/.env
```

```bash
# 防火墙（生产启用；个人开发内网可暂不启用）
sudo ufw allow 22/tcp
sudo ufw allow 80,443/tcp
sudo ufw --force enable
sudo ufw status
```

- **数据库端口 5432/6379 绝不对外**；仅 `127.0.0.1` 或内网。
- 个人开发仅本机访问时，服务端口绑 `127.0.0.1` 即安全，可不启 ufw。

---

## 7. 验证清单（≥4C8G 生产主流程；**2C2G 请用 §9.7**）

| 检查 | 命令 | 期望 |
| --- | --- | --- |
| Git | `git --version` | ≥ 2.34 |
| Docker | `docker run --rm hello-world` | 欢迎信息 |
| Compose | `docker compose version` | v2.x |
| PostgreSQL | `docker exec allroad-pg psql -U allroad -d allroad -c '\l'` | 列出库 |
| pgvector | `... -c "SELECT extversion ... vector;"` | ≥ 0.7 |
| Redis | `docker exec allroad-redis redis-cli ping` | PONG |
| Nginx（仅生产） | `nginx -v` | ≥ 1.24 |
| 端口暴露 | `ss -lntp \| grep -E '5432\|6379'` | 仅 127.0.0.1 |

---

## 8. 给 Agent 的执行约定（Linux 专用）

1. **先探测再选路径**：先读 §0，确认「Server 版 / Docker 来源 / 内存规格」，再决定走主流程还是 **§9 低配模式**（2C2G → §9，跳过 §3、§5）。
2. **幂等**：`docker --version` 成功且为 apt 版则跳过 §2 安装；容器用 `docker ps -a --format '{{.Names}}' | grep -qx allroad-pg || docker run ...`。
3. **网络**：Docker/apt 失败优先切换镜像源；`timeout 180` 包裹长命令。
4. **顺序**：Docker → 数据服务 → 应用；数据服务需先就绪。
5. **安全**：数据端口只绑 127.0.0.1；`.env` 权限 600、不入库。
6. **失败处理**：
   - GPG/源错误 → 重新下载 key，或换阿里云 docker-ce 源。
   - 镜像拉取超时 → 检查 `daemon.json` registry-mirrors 后 `systemctl restart docker`。
   - apt 依赖残缺 → `sudo apt-get -f install` 后重试。
   - 容器名冲突 → 说明已用其它方式启动过，先 `docker rm -f allroad-pg` 再按目标分支重建。
7. **验证优先**：完成每阶段跑对应验证（低配 §9.7 / 生产 §7），失败即停并报告「阶段 + 命令 + 错误」。

---

## 9. 低配模式：个人开发（2C2G Server 调优部署）

> 适用：**本机 Ubuntu 24.04 Server（无 GUI）/ x86_64 / 2 核 / 2G 内存 / 40G 盘（可用 ~22G）/ Docker 28.4.0(apt) / Python 3.12.3**。
> 定位：**仅个人开发与功能验证**，不承载团队生产。目标：**在 2G 内存下不 OOM、跑通单用户对话 + 多端同步**。
> **执行路径**：完成 §1、§2（已装 Docker 仅校验 compose）后，**数据服务用 §9.3 启动（替代 §3）**，**跳过 §5**，用 §9.7 验证。

### 9.0 磁盘预算（务必先看，40G 盘）

| 项目 | 估算占用 |
| --- | --- |
| 系统 + 现有已用 | ~16G（`df` 已用） |
| **swap（本文 2G）** | **2G** |
| Docker 镜像（pg + redis + api） | ~2–3G |
| PostgreSQL 数据 + 向量（起步） | < 1G，随使用增长 |
| 日志 / 临时 | ~1–2G |
| **可控余量** | 约 12–15G，需持续监控 |

> 若磁盘紧张：swap 可降到 1–2G；定期 `docker system prune`（见 §9.6）。

### 9.1 添加 2G swap（防 OOM 兜底）

```bash
sudo swapoff /swapfile 2>/dev/null || true
sudo fallocate -l 2G /swapfile      # 磁盘充裕可用 4G；本机建议 2G
sudo chmod 600 /swapfile
sudo mkswap /swapfile
sudo swapon /swapfile
grep -q '/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
sudo sysctl vm.swappiness=20
free -h        # 期望看到 Swap: 2.0Gi
```

> 若 `fallocate` 在该文件系统不可用，用 `sudo dd if=/dev/zero of=/swapfile bs=1M count=2048` 替代。

### 9.2 个人开发的服务清单（精简）

| 服务 | 是否启动 | 内存/CPU 上限 |
| --- | --- | --- |
| PostgreSQL(pgvector) | ✅ | 768M / 1.0 核 |
| Redis | ✅ | 256M / 0.5 核 |
| FastAPI (uvicorn) | ✅ | 512M / 1 核，**单 worker** |
| Agent worker | ⚠️ 合并 | 不单独起 celery/worker，逻辑跑在 API 进程内或串行 |
| Nginx | ❌ 跳过 §5 | 本地直连 `:8000` |
| MinIO | ❌ | 个人开发先用本地目录 |
| **RAGFlow** | ❌ 严禁同机 | 必须外置（它需 4G+） |
| 模型推理 | ❌ 本地 | 全部走**云端 API**（每用户自配） |

### 9.3 带内存 + CPU 上限启动数据服务

```bash
sudo mkdir -p /srv/allroad/{pgdata,redisdata} && sudo chown -R "$USER" /srv/allroad

# PostgreSQL：限内存 + 限 CPU + 调小参数
# 说明：command 末尾覆盖官方镜像默认启动参数（postgres -c ...），非自定义镜像
docker run -d --name allroad-pg --restart unless-stopped \
  --cpus=1.0 --memory=768m --memory-swap=1g \
  --log-opt max-size=20m --log-opt max-file=3 \
  -e POSTGRES_USER=allroad -e POSTGRES_PASSWORD='<强密码>' -e POSTGRES_DB=allroad \
  -p 127.0.0.1:5432:5432 -v /srv/allroad/pgdata:/var/lib/postgresql/data \
  pgvector/pgvector:pg16 \
  postgres -c shared_buffers=256MB -c work_mem=8MB -c maintenance_work_mem=64MB \
           -c max_connections=50 -c effective_cache_size=512MB -c wal_buffers=16MB

# Redis：限内存 + 限 CPU + LRU 淘汰
docker run -d --name allroad-redis --restart unless-stopped \
  --cpus=0.5 --memory=256m --memory-swap=384m \
  --log-opt max-size=20m --log-opt max-file=3 \
  -p 127.0.0.1:6379:6379 -v /srv/allroad/redisdata:/data \
  redis:7-alpine redis-server --appendonly yes --maxmemory 128mb --maxmemory-policy allkeys-lru

# 启用向量扩展
docker exec -it allroad-pg psql -U allroad -d allroad -c "CREATE EXTENSION IF NOT EXISTS vector;"
```

### 9.4 API 运行方式（单 worker + 资源上限）

```bash
# 本地直接跑（推荐，便于调试）：系统 python3 的 venv + 单 worker
source .venv/bin/activate
uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1

# 如需容器跑，加内存/CPU 与日志上限，端口仅绑本地：
# docker run -d --name allroad-api --cpus=1 --memory=512m --memory-swap=768m \
#   --log-opt max-size=20m --log-opt max-file=3 \
#   -p 127.0.0.1:8000:8000 --env-file deploy/.env allroad-api:dev
```

> **禁止多 worker / 禁止 celery 并发**：2G 下并发任务会 OOM。Agent 内部工具执行**串行**、并发闸门设为 1~2。

### 9.5 docker compose 资源限制参考片段（低配）

```yaml
# deploy/docker-compose.dev.yml（片段）
services:
  api:
    mem_limit: 512m
    memswap_limit: 768m
    cpus: 1.0
    ports: ["127.0.0.1:8000:8000"]
    command: ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
    logging: { driver: json-file, options: { max-size: "20m", max-file: "3" } }
  postgres:
    mem_limit: 768m
    memswap_limit: 1g
    cpus: 1.0
    command: ["postgres","-c","shared_buffers=256MB","-c","work_mem=8MB","-c","maintenance_work_mem=64MB","-c","max_connections=50"]
    logging: { driver: json-file, options: { max-size: "20m", max-file: "3" } }
  redis:
    mem_limit: 256m
    memswap_limit: 384m
    cpus: 0.5
    command: ["redis-server","--appendonly","yes","--maxmemory","128mb","--maxmemory-policy","allkeys-lru"]
    logging: { driver: json-file, options: { max-size: "20m", max-file: "3" } }
```

### 9.6 日志与磁盘管理（40G 盘，可用 22G）

- 所有容器加日志轮转：`--log-opt max-size=20m --log-opt max-file=3`。
- 定期清理（**谨慎**，确认无重要数据）：
  ```bash
  docker system df                 # 先看占用
  docker image prune -f            # 清理悬空镜像
  docker builder prune -f          # 清理构建缓存
  ```
- 监控：`df -h /`、`docker system df`；PG 数据目录务必在 40G 盘（/srv 下）。

### 9.7 验证（低配模式）

| 检查 | 命令 | 期望 |
| --- | --- | --- |
| swap 生效 | `free -h` | Swap ≈ 2G |
| 容器资源 | `docker stats --no-stream` | 各容器内存不超其上限 |
| PostgreSQL | `docker exec allroad-pg psql -U allroad -d allroad -c '\l'` | 正常 |
| pgvector | `... -c "SELECT extversion FROM pg_extension WHERE extname='vector';"` | ≥ 0.7 |
| Redis | `docker exec allroad-redis redis-cli ping` | PONG |
| 系统内存 | `free -h` | 可用内存 + swap 有余量（宿主 total 会略超 2G，靠 swap 兜底） |

> 注意：2G 内存下「宿主系统 + 全部容器」总量会略超物理内存，靠 swap 兜底属正常；持续观察 `free -h` 与 `docker stats`，若频繁 swap 抖动，考虑升内存。

### 9.8 注意事项（2G 特有）

1. **本机已确认 Server 版（无 GUI）**；若误装桌面版，先 `sudo systemctl set-default multi-user.target` 重启，释放 GUI 占用。
2. **Agent 并发设为 1~2**，长任务串行；否则容易 OOM。
3. **pgvector 建索引**在数据量大时吃内存，建议小批量，必要时临时降低 `maintenance_work_mem`。
4. 若频繁 OOM，优先**升内存到 4G**，其次再加 swap；不要靠无限加 swap（SSD 频繁交换会拖慢）。
5. 该配置仅验证功能正确性；**不做压测**（2C2G 吞吐不代表生产）。
6. 一旦需要支撑小团队，按主流程（§3/§5/§7）扩容到 **4C8G 起、推荐 8C16G + 100G**。
