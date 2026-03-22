---
name: browser-bridge
description: |
  通过 Chrome Extension + 本地/远端守护进程控制用户的浏览器。可以列出标签页、读取页面内容、导航、点击、输入文字、截图、滚动等。
  无需重启浏览器，无需 --remote-debugging-port，天然共享用户的登录态。支持连接远端机器的浏览器。
  当用户需要浏览器操作时使用此 skill：打开网页、读取页面、搜索网站内容、操作已登录的 Web 应用（如 x.com 等）。
  触发关键词：浏览器、browser、打开网页、读取页面、截图、标签页、web 操作、远端浏览器。
  即使用户没有明确说"浏览器"，只要任务涉及访问 Web 页面或操作已登录的 Web 应用，都应该使用此 skill。
---

# Browser Bridge

通过 Chrome Extension + WebSocket 守护进程 + CLI/HTTP API 控制用户的 Chrome 浏览器。

## 架构

```
Agent/CLI --HTTP:8766--> Python Daemon --WS:8765--> Chrome Extension --chrome.* APIs--> 浏览器页面
```

核心优势：Extension 天然共享浏览器的登录态，无需重启 Chrome，无需开调试端口。

## 项目位置

browser-bridge 的位置因机器而异，使用前先确认路径：

```bash
# 如果不知道路径，用以下命令查找
find ~ -name "browser-cli.py" 2>/dev/null | head -3
```

确认路径后设置变量（后续命令均使用此变量）：

```bash
BB=~/browser-bridge      # 根据实际路径调整
CLI=$BB/cli/browser-cli.py
```

## 前置条件

1. **守护进程必须运行**（在浏览器所在机器上）：
   ```bash
   nohup python3 $BB/daemon/server.py > /tmp/browser-bridge.log 2>&1 &
   ```

2. **Chrome Extension 已安装**（从 `$BB/extension/` 目录加载）

3. **检查连接状态**：
   ```bash
   python3 $CLI status
   # daemon: running, extension: connected → 一切正常
   ```

## 远端浏览器操作

如果 Agent 在本地但浏览器/守护进程在远端机器，直接用远端 IP 调用 HTTP API：

```bash
HOST=http://<remote-host>:8766
curl $HOST/status
curl $HOST/tabs
curl -X POST $HOST/read-page -H "Content-Type: application/json" -d '{"mode": "text"}'
```

MCP 配置中设置 `BROWSER_BRIDGE_HOST` 环境变量指向远端：
```json
{ "env": { "BROWSER_BRIDGE_HOST": "http://<remote-host>:8766" } }
```

**Extension 切换 WS 端点**：点击工具栏的 Browser Bridge 图标，在 Popup 中添加/选择预设地址，即可切换并重新连接。

## CLI 命令参考

```bash
python3 $CLI status
python3 $CLI tabs
python3 $CLI tab <tab_id>
python3 $CLI new-tab [url]
python3 $CLI navigate <url> [--tab <id>]
python3 $CLI read [--tab <id>] [--mode text|html|metadata] [--selector <sel>]
python3 $CLI click <selector> [--tab <id>]
python3 $CLI type <selector> <text> [--tab <id>]
python3 $CLI press-key <key> [--tab <id>] [--selector <sel>]
python3 $CLI scroll [--tab <id>] [--direction up|down|top|bottom] [--amount <px>]
python3 $CLI wait <selector> [--tab <id>] [--timeout <ms>]
python3 $CLI screenshot [--tab <id>] [--output <file>]
```

## 典型使用模式

### 读取已登录页面

```bash
python3 $CLI tabs
python3 $CLI read --tab <id> --mode text
python3 $CLI read --tab <id> --selector "table" --mode text
```

### 导航并等待加载

```bash
python3 $CLI new-tab "https://example.com"
sleep 3
python3 $CLI read --tab <id> --mode metadata
```

### 滚动浏览长页面

```bash
python3 $CLI scroll --tab <id> --direction down --amount 2000
sleep 2
python3 $CLI read --tab <id> --mode text
```

## 重要经验

### SPA 输入框（React/Vue）

`type` 命令内置三层兼容策略：execCommand → React reactProps → nativeSetter+InputEvent。

若 `type` 后 Enter 不触发搜索，改为**点击自动补全建议项**：

```bash
python3 $CLI type "input" "关键词" --tab <id>
sleep 1
python3 $CLI click "[class*='suggest'] [class*='item']:first-child" --tab <id>
```

### 截图权限问题

Extension 刷新后截图可能报错。先对目标 tab 执行一次 `read` 或 `click`，再截图。

### 守护进程重启

```bash
pkill -f "python3.*server.py"
sleep 2
nohup python3 $BB/daemon/server.py > /tmp/browser-bridge.log 2>&1 &
# Extension 会在 3 秒内自动重连
```

修改 `background.js` / `manifest.json` 后，需要在 `chrome://extensions/` 手动刷新插件。

## HTTP API（Agent 直接调用）

```bash
HOST=http://localhost:8766

curl $HOST/status
curl $HOST/tabs
curl -X POST $HOST/read-page -H "Content-Type: application/json" -d '{"tabId": 123, "mode": "text"}'
curl -X POST $HOST/click   -H "Content-Type: application/json" -d '{"tabId": 123, "selector": ".btn"}'
```

所有端点：`GET /status /tabs /tabs/{id}` | `POST /new-tab /navigate /read-page /execute /click /type /press-key /screenshot /scroll /wait`
