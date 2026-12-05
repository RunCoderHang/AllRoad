# 03 · Apple 端开发（macOS）环境准备

> 版本：v0.4 ｜ 日期：2026-11-30
> 适用：在 macOS 上构建 AllRoad 的 iPhone / macOS App（Swift + SwiftUI，Multiplatform）。
> **本分册自包含，可单独交给 Agent 执行。**
> 现状：App **目前仅自用**（TestFlight / 开发者签名），后续可能上架 App Store；**暂不接入第三方登录**。
> 重要：Xcode **无法被 Agent 静默安装**（需 Apple ID 交互下载），Agent 负责「检查/引导/校验」，安装动作需用户手动完成。

---

## 0. 前置检查

```bash
sw_vers            # macOS 版本（Xcode 15 需 macOS 13.5+ / 14 需 14.0+）
uname -m           # 建议 arm64（Apple Silicon）
df -h /            # 磁盘：Xcode + 模拟器建议预留 ≥ 30G
xcode-select -p    # 查看当前开发者目录
```

---

## 1. Command Line Tools

```bash
xcode-select --install 2>/dev/null || echo "CLT 已安装或已触发安装弹窗"
# 验证
xcode-select -p
clang --version | head -1
```

> 若弹出 GUI 安装窗口，需用户点击安装并等待完成。

---

## 2. Xcode（≥ 15）

**安装（需用户手动，二选一）：**

- App Store 搜索 “Xcode” 安装；或
- 到 https://developer.apple.com/download/all/ 下载对应 `.xip` 解压到 `/Applications`。

**安装后（可脚本化）：**

```bash
# 接受许可 + 首次启动组件
sudo xcodebuild -license accept
sudo xcodebuild -runFirstLaunch || true

# 指向正确的开发者目录
sudo xcode-select -s /Applications/Xcode.app/Contents/Developer

# 验证
xcodebuild -version      # Xcode 15.x
```

---

## 3. Swift 与模拟器

```bash
swift --version          # Swift 5.9+
xcrun simctl list devices | grep -i iphone | head   # 列出 iPhone 模拟器
# 若需下载额外模拟器运行时：Xcode → Settings → Platforms，或
# xcodebuild -downloadPlatform iOS
```

---

## 4. 可选：swift-openapi-generator（生成 Swift SDK）

> 后续用 `contracts/openapi.yaml` 生成 Swift 客户端时使用，可在生成阶段再装。

```bash
# 方式 A：Homebrew
brew install swift-openapi-generator
swift-openapi-generator --version

# 方式 B：作为 SwiftPM 插件依赖加入 App 工程（生成时使用）
```

---

## 5. Apple 账号与分发（结合现状：仅自用）

| 场景 | 需要的账号 | 说明 |
| --- | --- | --- |
| 模拟器运行 | 免费 Apple ID | 无需开发者账号 |
| 真机调试（个人设备） | 免费 Apple ID（个人 Team） | Xcode 登录后可直接装到自己设备，证书 7 天需重签 |
| TestFlight / 上架 App Store | **付费 Apple Developer Program（$99/年）** | 需要真机分发或上架时再申请 |

- **暂不做第三方登录**：因此当前**不强制**提供 Sign in with Apple；若日后上架且新增第三方登录，需按 Apple 规则补充（届时再评估）。
- 当前仅自用 → 用免费 Apple ID 即可，不必立即付费。

---

## 6. 验证清单（全过 = Apple 端就绪）

| 检查 | 命令 | 期望 |
| --- | --- | --- |
| CLT | `xcode-select -p` | 指向 Xcode/CLT 路径 |
| Xcode | `xcodebuild -version` | 15.x |
| Swift | `swift --version` | 5.9+ |
| 模拟器 | `xcrun simctl list devices \| grep -i iphone` | 至少一个 iPhone 设备 |
| （可选）generator | `swift-openapi-generator --version` | 正常输出 |

---

## 7. 给 Agent 的执行约定（Apple 端专用）

1. **安装需人工**：Xcode 属交互式安装，Agent 只做「检测 → 提示用户从 App Store / 开发者网站安装 → 安装后校验」，**不要尝试静默安装**。
2. **CLT 可脚本触发**：`xcode-select --install` 后等待用户完成弹窗，再校验 `xcode-select -p`。
3. **许可与路径**：`xcodebuild -license accept`、`xcode-select -s` 需 sudo，执行前确认用户授权。
4. **磁盘/运行时**：模拟器运行时体积大，下载前检查磁盘。
5. **验证优先**：完成每阶段跑第 6 节对应项，失败即停并报告「阶段 + 命令 + 错误」。
6. **账号**：仅自用用免费 Apple ID；如用户要求上架/TestFlight，先提示需付费开发者账号。
