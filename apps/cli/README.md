# AllRoad CLI（M4）

零依赖 Node ESM 命令行客户端（Node ≥ 20，推荐 Node 22），通过 AllRoad HTTP/WS 接口与中枢同步。

## 安装

```bash
cd apps/cli
npm link          # 或直接把 bin/allroad.mjs 加入 PATH，例如 alias allroad="node /path/to/apps/cli/bin/allroad.mjs"
allroad --help
```

## 登录

```bash
# 生产（IP 自签证书入口需临时跳过证书校验；域名备案后可去掉）
NODE_TLS_REJECT_UNAUTHORIZED=0 allroad login --url https://121.40.40.75 --username allroad --password '你的密码'

# 本地后端
allroad login --url http://127.0.0.1:8000 --username allroad --password '你的密码'

# 开启 TOTP 二次验证时追加 --totp 123456
```

- 凭据保存在 `~/.allroad/config.json`（权限 600，可用 `ALLROAD_CONFIG` 指定路径）。
- 登录上报设备信息（`platform: cli`），可在 Web「设备与同步」中查看与远程登出。
- access token 过期时自动用 refresh token 刷新。

## 常用命令

```bash
allroad status                          # 登录状态、当前智能体/会话
allroad agents                          # 智能体列表（当前带 *）
allroad agents use 编剧专家              # 切换当前智能体
allroad agents create --name 代码评审 --prompt "你是严格的代码评审专家" --tools calc,kb_retrieve
allroad skills                          # 技能列表

# 定时任务（快捷频率 + Cron）
allroad task                            # 列表
allroad task create --name 早报 --prompt "总结今天 AI 新闻" --daily 09:00
allroad task create --name 巡检 --prompt "检查服务状态" --every 2h --agent 运维助手
allroad task create --name 周报 --prompt "生成本周复盘" --weekly 1,5@18:00
allroad task create --name 高级 --prompt "..." --cron "0 9 * * 1-5" --tz Asia/Shanghai
allroad task run 早报 --wait            # 立即运行并等待结果摘要
allroad task runs 早报                  # 运行历史
allroad task disable 早报 / enable 早报 / delete 早报

# 同步与会话
allroad sync status
allroad sync pull --limit 15            # 最近会话（按日期分组）

# 对话（WebSocket 流式输出）
allroad chat                            # 交互 REPL：/new /agent <名称> /agents /skills /task /sync /history /exit
allroad chat --agent 编剧专家 --message "帮我写一个开场白"
```

## 全局选项

- `--url <地址>`：临时覆盖服务器地址
- `--json`：列表类命令输出原始 JSON（便于脚本集成）
- `--help` / `--version`

## 测试

```bash
cd apps/cli && node --test
```

覆盖参数解析、调度参数解析与描述、配置文件读写（0600）、API 客户端错误映射与 401 自动刷新、WebSocket 地址生成。
