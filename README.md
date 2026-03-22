# Browser Bridge

通过 Chrome Extension + 本地/远端守护进程，让 AI Agent 控制你的浏览器。

无需重启 Chrome，无需 `--remote-debugging-port`，天然共享你的登录态。支持通过插件 Popup 一键切换连接远端机器的浏览器。

## 架构

```
Agent / CLI  --HTTP:8766-->  Python Daemon  --WS:8765-->  Chrome Extension  --chrome.* APIs-->  浏览器
```

| 组件 | 说明 |
|------|------|
| `daemon/server.py` | Python 守护进程，提供 WebSocket server（与 Extension 通信）和 HTTP API（供 CLI/Agent 调用） |
| `extension/` | Chrome Extension (Manifest V3)，通过 chrome.tabs / chrome.scripting API 操作浏览器 |
| `cli/browser-cli.py` | 命令行工具，通过 HTTP 调用守护进程 |
| `mcp/server.py` | MCP server，供 AI Agent（Claude 等）直接调用 |
| `skills/` | Agent Skill 定义，帮助 AI Agent 理解如何使用本工具 |

## 为什么不用 CDP？

Chrome DevTools Protocol (`--remote-debugging-port`) 需要以特殊参数重启浏览器，且存在诸多实际障碍：

- 已有 Chrome 实例运行时，新启动的实例会加入已有进程，启动参数被忽略
- 无 GUI 环境（如 SSH session）无法启动 Chrome

Browser Bridge 的 Extension 方案完全避开了这些问题：装一个插件就能用。

---

## 快速开始

### 1. 克隆仓库

```bash
git clone <仓库地址> browser-bridge
cd browser-bridge
BB=$(pwd)
```

### 2. 安装 Python 依赖

```bash
pip3 install aiohttp websockets
```

### 3. 启动守护进程

```bash
# 前台运行（看日志）
python3 $BB/daemon/server.py

# 后台运行（推荐）
nohup python3 $BB/daemon/server.py > /tmp/browser-bridge.log 2>&1 &
```

### 4. 安装 Chrome Extension

1. 打开 `chrome://extensions/`
2. 右上角开启 **开发者模式**
3. 点击 **"加载已解压的扩展程序"**
4. 选择本仓库的 `extension/` 目录

### 5. 验证连接

```bash
python3 $BB/cli/browser-cli.py status
# 期望输出: {"daemon": "running", "extension": "connected", "pending_requests": 0}
```

---

## 配置 MCP（供 AI Agent 使用）

将以下配置添加到你的 Claude 客户端 MCP 配置文件中：

**CodeMaker / Claude Code** — 编辑 `~/.codemaker/mcp.json` 或 `~/.claude/claude_desktop_config.json`：

```json
{
  "mcpServers": {
    "browser-bridge": {
      "command": "python3",
      "args": ["/path/to/browser-bridge/mcp/server.py"],
      "env": {
        "BROWSER_BRIDGE_HOST": "http://localhost:8766"
      }
    }
  }
}
```

将 `/path/to/browser-bridge` 替换为实际路径（即上面 `$BB` 的值）。

如果守护进程在**远端机器**，将 `localhost` 替换为对应 IP，并确保 8766 端口可访问。

---

## 安装 Agent Skills（可选，推荐）

`skills/` 目录提供了两个 Agent Skill，让 AI Agent 在对话中自动知道如何使用本工具：

```bash
SKILLS_DIR=~/.claude/skills/agents-skills   # 根据你的 Agent 配置调整

mkdir -p $SKILLS_DIR/browser-bridge $SKILLS_DIR/add-browser-bridge

# browser-bridge：浏览器操作使用指南
cp $BB/skills/browser-bridge/SKILL.md $SKILLS_DIR/browser-bridge/

# add-browser-bridge：在新机器初始化环境的向导
cp $BB/skills/add-browser-bridge/SKILL.md $SKILLS_DIR/add-browser-bridge/

echo "Skills 已安装，重启 Agent 后生效"
```

安装后，Agent 在需要操作浏览器时会自动参考 `browser-bridge` skill；当你说"在新机器上装 browser-bridge"时，会自动触发 `add-browser-bridge` skill 引导你完成安装。

---

## 切换 WebSocket 地址（连接远端浏览器）

点击 Chrome 工具栏中的 **Browser Bridge 图标**，弹出 Popup：

- **预设列表**：点击某行即切换并重新连接（紫色高亮为当前激活）
- **添加预设**：填写名称和 `ws://...` 地址，按回车或点「添加」保存
- **状态指示灯**：🟢 已连接 / 🟡 连接中 / 🔴 未连接
- 配置持久化到 `chrome.storage.local`，重启浏览器后自动恢复

默认地址：`ws://localhost:8765`

---

## CLI 命令

```bash
CLI=$BB/cli/browser-cli.py

python3 $CLI status                                           # 检查状态
python3 $CLI tabs                                             # 列出所有标签页
python3 $CLI new-tab "https://example.com"                    # 新开标签页
python3 $CLI navigate "https://x.com" --tab <id>              # 导航
python3 $CLI read --tab <id> --mode text                       # 读取页面文本
python3 $CLI read --tab <id> --mode metadata                   # 读取页面元数据
python3 $CLI read --tab <id> --selector "table" --mode html    # 读取指定元素
python3 $CLI click ".submit-btn" --tab <id>                    # 点击元素
python3 $CLI type "input[name='q']" "关键词" --tab <id>        # 输入文字
python3 $CLI press-key Enter --tab <id> --selector "input"     # 按键
python3 $CLI scroll --tab <id> --direction down --amount 2000  # 滚动
python3 $CLI wait ".result-list" --tab <id> --timeout 10000    # 等待元素
python3 $CLI screenshot --tab <id> -o page.png                 # 截图
```

---

## HTTP API

守护进程暴露 HTTP API（默认端口 8766）：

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

```bash
curl http://localhost:8766/tabs

curl -X POST http://localhost:8766/read-page \
  -H "Content-Type: application/json" \
  -d '{"tabId": 123, "mode": "text"}'
```

---

## 配置项

守护进程支持自定义端口：

```bash
python3 daemon/server.py --ws-port 8765 --http-port 8766
```

Extension 默认 WS 地址在 `extension/background.js` 顶部，也可通过 Popup 动态修改：

```javascript
const DEFAULT_WS_URL = "ws://localhost:8765";
```

---

## License

MIT