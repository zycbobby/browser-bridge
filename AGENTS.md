# AGENTS.md

本文件供 AI Agent（如 Claude Code、OpenClaw 等）在操作本项目时参考。

## 项目概述

Browser Bridge 是一个浏览器控制桥接工具，由三个组件组成：

- **daemon/server.py** — Python 异步守护进程（aiohttp + websockets）
- **extension/** — Chrome Extension (Manifest V3)，Service Worker 架构
- **cli/browser-cli.py** — CLI 工具，纯 stdlib（urllib），无额外依赖

## 开发约定

### 修改 Extension 后

修改 `extension/background.js` 或 `extension/manifest.json` 后，需要提醒用户：

1. 去 `chrome://extensions/` 点击 Browser Bridge 的刷新按钮
2. 如果新增了权限（如 `debugger`），可能需要用户确认

**不要自行尝试自动刷新 Extension** — Chrome 没有提供这样的 API。

### 修改 Daemon 后

修改 `daemon/server.py` 后需要重启守护进程：

```bash
pkill -f "python3.*server.py"
sleep 2
nohup python3 daemon/server.py > /tmp/browser-bridge.log 2>&1 &
```

Extension 会在 3 秒内自动重连（内置 reconnect 机制和 keep-alive alarm）。

### 添加新的 Action

如果需要添加新的浏览器操作能力，需要修改三个文件：

1. **extension/background.js**
   - 在 `dispatch()` switch 中添加 case
   - 实现对应的 async function
   - 使用 `chrome.scripting.executeScript` 在页面中执行代码

2. **daemon/server.py**
   - 添加 HTTP handler function
   - 在 `create_http_app()` 中注册路由
   - handler 调用 `send_to_extension(action, params)` 转发给 Extension

3. **cli/browser-cli.py**
   - 添加 `cmd_xxx(args)` function
   - 在 `main()` 中添加 argparse subcommand
   - 在 `commands` dict 中注册

## 已知限制

### chrome.debugger API

MV3 Service Worker 中的 `chrome.debugger.attach` 不可靠。即使目标 tab URL 正确，也可能报错 "Cannot access a chrome-extension:// URL of different extension"。

**始终使用 `chrome.scripting.executeScript` 替代 debugger API。**

### CSP 限制

某些网站（如内网应用）有严格的 Content Security Policy，会阻止 `eval()`。因此 `execute_script` action 在这些页面上不可用。使用 `chrome.scripting.executeScript` 的 `func` + `args` 模式替代字符串 eval。

### SPA 输入框

现代 SPA 框架（React、Vue）通过 virtual DOM 管理 input 状态，直接设置 `el.value` 不会触发框架的状态更新。当前 `typeText` 实现了三层兼容策略（execCommand → reactProps → nativeSetter），但某些框架仍可能不响应。

如果 type 后 Enter 不触发搜索，改为**点击搜索建议/自动补全下拉项**。

### 截图权限

Extension 刷新后 `activeTab` 权限失效，截图可能报错。先对目标 tab 执行一次交互操作（click/read）再截图。

## 特定网站经验

### km.netease.com

- 搜索框是 `<div class="search__input_*">`，不是 `<input>`
- 点击该 div 后才弹出真正的 input
- URL `?query=xxx` 参数被 SPA 忽略
- 正确流程：click div → type input → click 搜索建议 `[class*='search'] [class*='item']`

### idp.netease.com

- 使用 Ant Design 组件库
- 翻页按钮：`.ant-pagination-next button`
- 表格数据：`read --selector "table" --mode text`

### x.com

- 已登录状态下可直接读取 Timeline
- 滚动加载：scroll down → sleep 2 → read
- 推文元素：`[data-testid="tweet"]`

## 技术栈

- Python 3.10+, aiohttp, websockets
- Chrome Extension Manifest V3
- WebSocket (Extension ↔ Daemon)
- HTTP/REST (CLI/Agent ↔ Daemon)
