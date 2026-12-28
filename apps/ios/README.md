# AllRoad iOS（M5 · SwiftUI）

原生 iPhone 客户端，与 Web / CLI 共享同一账号、会话、智能体、定时任务与长期记忆。

## 环境与构建

- Xcode 14.3+（iOS 16.0+ 部署目标），Swift 5.8
- 工程由 `xcodegen` 根据 `project.yml` 生成，仓库已包含生成的 `AllRoad.xcodeproj`，可直接打开；修改文件结构后可重新生成：

```bash
cd apps/ios
xcodegen generate          # 可选：重新生成 AllRoad.xcodeproj
xcodebuild -project AllRoad.xcodeproj -scheme AllRoad \
  -destination 'generic/platform=iOS Simulator' -derivedDataPath /tmp/allroad-ios-dd \
  build-for-testing CODE_SIGNING_ALLOWED=NO
# 有可用模拟器时运行单元测试：
xcodebuild test -project AllRoad.xcodeproj -scheme AllRoad \
  -destination 'platform=iOS Simulator,name=iPhone 14' CODE_SIGNING_ALLOWED=NO
```

## 功能

- **登录**：服务器地址（默认 `https://121.40.40.75`）、用户名/密码，开启 TOTP 时自动出现 6 位动态码输入；令牌存 Keychain，access token 过期自动刷新。
- **会话**：按自然日分组（今天 / 昨天 / M月d日 / yyyy年M月d日）、下拉刷新、新建会话、左滑删除；首条消息后自动标题会实时同步。
- **流式聊天**：WebSocket 监听 `message.delta` / `message.created` / `agent.status`，实时流式显示；支持停止生成；WebSocket 不可用时自动回退轮询；消息下展示模型名、📌 记忆条数、📚 知识库条数、🔧 工具调用。
- **智能体**：列表查看人设简介与工具，选择智能体一键开始新对话。
- **定时任务**：列表展示调度规则/下次与上次运行/最近状态，支持启停、立即运行、查看运行历史并跳转到对应会话。
- **长期记忆**：列表、搜索、左滑删除、手动新增（类型 + 内容）。
- **设置**：修改服务器地址（保存并重新登录）、查看账号信息与两步验证状态、退出登录。

## 网络与安全说明

- 自托管场景下，应用允许通过 **IP 直连** 时信任自签证书（`AllRoadURLSessionDelegate` 仅对 IP 字面量主机放宽）；域名 + 正式证书（如 `aishawn.cn` 备案后）仍走系统默认严格校验。
- `Info.plist` 开启 `NSAllowsArbitraryLoads` 以兼容自托管 HTTP / 自签 HTTPS 地址；如需上架 App Store 可改为按域名配置 ATS 例外。
- 凭据仅保存在本机 Keychain（`kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`）。

## 目录结构

```
AllRoad/
  AllRoadApp.swift        入口 + 登录态路由
  AppModel.swift          登录态、共享列表（会话/智能体/任务/记忆）
  APIClient.swift         REST 客户端、401 自动刷新、自签证书处理
  WebSocketClient.swift   流式事件（URLSessionWebSocketTask）
  Models.swift            接口模型与 JSONValue
  Formatters.swift        日期解析、按日分组、调度描述
  KeychainStore.swift     令牌存储
  LoginView / MainTabView / ConversationListView / ChatView
  AgentsView / TasksView / MemoriesView / SettingsView
AllRoadTests/
  AllRoadTests.swift      模型解码、日期分组、调度描述、API 客户端（MockURLProtocol）
```
