# Browser Bridge

通过 Chrome Extension + 本地守护进程，让 AI Agent 控制你的浏览器。

无需重启 Chrome，无需 `--remote-debugging-port`，天然共享你的登录态。

## 架构

```
Agent / CLI  --HTTP:8766-->  Python Daemon  --WS:8765-->  Chrome Extension  --chrome.* APIs-->  浏览器
```

| 组件 | 说明 |
|------|------|
| `daemon/server.py` | Python 守护进程，提供 WebSocket server（与 Extension 通信）和 HTTP API（供 CLI/Agent 调用） |
| `extension/` | Chrome Extension (Manifest V3)，通过 chrome.tabs / chrome.scripting API 操作浏览器 |
| `cli/browser-cli.py` | 命令行工具，通过 HTTP 调用守护进程 |

## 为什么不用 CDP？

Chrome DevTools Protocol (`--remote-debugging-port`) 需要以特殊参数重启浏览器，且存在诸多实际障碍：

- 已有 Chrome 实例运行时，新启动的实例会加入已有进程，启动参数被忽略
- `chrome://inspect` 的 "allow remote debugging" 与 CDP HTTP API 是不同机制
- 无 GUI 环境（如 SSH session）无法启动 Chrome

Browser Bridge 的 Extension 方案完全避开了这些问题：装一个插件就能用。

## 快速开始

### 1. 安装依赖

```bash
pip install aiohttp websockets
```

### 2. 安装 Chrome Extension

1. 打开 `chrome://extensions/`
2. 开启 "开发者模式"
3. 点击 "加载已解压的扩展程序"
4. 选择 `extension/` 目录

### 3. 启动守护进程

```bash
python3 daemon/server.py
```

### 4. 验证连接

```bash
python3 cli/browser-cli.py status
# 输出: {"daemon": "running", "extension": "connected", "pending_requests": 0}
```

## CLI 命令

### 标签页管理

```bash
# 列出所有标签页
python3 cli/browser-cli.py tabs

# 新开标签页
python3 cli/browser-cli.py new-tab "https://example.com"

# 获取标签页详情
python3 cli/browser-cli.py tab <tab_id>
```

### 页面读取

```bash
# 读取页面纯文本
python3 cli/browser-cli.py read --tab <id>

# 读取页面元数据（title, url, links）
python3 cli/browser-cli.py read --tab <id> --mode metadata

# 读取指定元素的 HTML
python3 cli/browser-cli.py read --tab <id> --selector "table" --mode html
```

### 导航与交互

```bash
# 导航
python3 cli/browser-cli.py navigate "https://x.com" --tab <id>

# 点击元素
python3 cli/browser-cli.py click ".submit-btn" --tab <id>

# 输入文字（兼容 React/Vue 等 SPA 框架）
python3 cli/browser-cli.py type "input[name='search']" "关键词" --tab <id>

# 按键
python3 cli/browser-cli.py press-key Enter --tab <id> -s "input"

# 滚动
python3 cli/browser-cli.py scroll --tab <id> --direction down --amount 2000

# 等待元素出现
python3 cli/browser-cli.py wait ".result-list" --tab <id> --timeout 10000
```

### 截图

```bash
python3 cli/browser-cli.py screenshot --tab <id> -o page.png
```

## HTTP API

守护进程同时暴露 HTTP API（默认端口 8766），Agent 可直接调用：

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/status` | 检查守护进程和 Extension 状态 |
| GET | `/tabs` | 列出所有标签页 |
| GET | `/tabs/{id}` | 获取标签页详情 |
| POST | `/new-tab` | 新开标签页 |
| POST | `/navigate` | 导航到 URL |
| POST | `/read-page` | 读取页面内容 |
| POST | `/click` | 点击元素 |
| POST | `/type` | 输入文字 |
| POST | `/press-key` | 按键 |
| POST | `/screenshot` | 截图 |
| POST | `/scroll` | 滚动 |
| POST | `/wait` | 等待元素出现 |
| POST | `/execute` | 执行 JavaScript |

示例：

```bash
curl http://localhost:8766/tabs

curl -X POST http://localhost:8766/read-page \
  -H "Content-Type: application/json" \
  -d '{"tabId": 123, "mode": "text"}'
```

## SPA 输入框兼容

现代 SPA 应用的输入框不响应简单的 `el.value = text`。`type` 命令实现了三层兼容策略：

1. **execCommand('insertText')** — 模拟真实用户输入，优先使用
2. **React __reactProps$ onChange** — 直接调用 React 事件处理器
3. **nativeSetter + InputEvent** — 使用原生 value setter 逐字输入并触发 InputEvent

如果输入后自动补全出现但 Enter 不触发搜索，改为**点击搜索建议项**：

```bash
python3 cli/browser-cli.py type "input" "关键词" --tab <id>
sleep 1
python3 cli/browser-cli.py click "[class*='suggest'] [class*='item']" --tab <id>
```

## 配置

守护进程支持自定义端口：

```bash
python3 daemon/server.py --ws-port 8765 --http-port 8766
```

Extension 的 WebSocket 地址在 `extension/background.js` 顶部配置：

```javascript
const DAEMON_WS_URL = "ws://localhost:8765";
```

## License

MIT
