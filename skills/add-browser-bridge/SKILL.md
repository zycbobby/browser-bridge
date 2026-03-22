---
name: add-browser-bridge
description: |
  在新机器上安装和配置 Browser Bridge 的完整向导。
  当用户说"在新机器上安装 browser-bridge"、"帮我配置 browser bridge"、"在这台机器上也装上 browser bridge"、
  "把 browser bridge 部署到远端服务器"、"新机器怎么用 browser bridge" 时使用此 skill。
  会自动检测环境、克隆/复制代码、安装依赖、启动守护进程，并给出 Chrome Extension 安装步骤。
---

# Add Browser Bridge

在新机器上完整部署 Browser Bridge，让 AI Agent 通过 HTTP/WebSocket 控制该机器上的 Chrome 浏览器。

## 概览

Browser Bridge 由三个部分组成：

| 组件 | 说明 |
|------|------|
| `daemon/server.py` | Python 守护进程，桥接 HTTP API ↔ Chrome Extension |
| `extension/` | Chrome Extension (MV3)，执行实际浏览器操作 |
| `mcp/server.py` | MCP server，供 AI Agent（Claude 等）直接调用 |
| `cli/browser-cli.py` | 命令行工具（可选） |

---

## Step 1：获取代码

**首先确认仓库地址**（询问用户，或查看当前机器上的已有安装）。

### 方式 A：从 Git 克隆

```bash
git clone <仓库地址> browser-bridge
cd browser-bridge
```

### 方式 B：从已有机器 scp 复制

```bash
# 在源机器上打包（询问用户源机器路径）
tar -czf browser-bridge.tar.gz -C <源路径父目录> browser-bridge

# 传输到目标机器
scp browser-bridge.tar.gz user@<目标机器>:~/

# 在目标机器上解压
tar -xzf ~/browser-bridge.tar.gz -C ~/
```

### 方式 C：检查是否已存在

```bash
find ~ -name "browser-cli.py" 2>/dev/null | head -5
```

---

## Step 2：确认项目路径并安装 Python 依赖

```bash
# 确认路径（替换为实际路径）
BB=~/browser-bridge
echo "项目路径: $BB"
ls $BB

# 安装依赖
pip3 install aiohttp websockets

# 验证
python3 -c "import aiohttp, websockets; print('依赖 OK')"
```

---

## Step 3：启动守护进程

```bash
# 后台运行（推荐）
nohup python3 $BB/daemon/server.py > /tmp/browser-bridge.log 2>&1 &
echo "PID: $!"

# 验证启动（等 2 秒）
sleep 2
curl http://localhost:8766/status
# 期望: {"daemon": "running", "extension": "disconnected", ...}
# extension disconnected 是正常的，Extension 还未安装
```

自定义端口（默认 WS:8765 / HTTP:8766）：
```bash
python3 $BB/daemon/server.py --ws-port 8765 --http-port 8766
```

---

## Step 4：安装 Chrome Extension

> 必须在有 Chrome 的机器上手动操作，无法自动化。

1. 打开 Chrome → 地址栏输入 `chrome://extensions/`
2. 右上角开启 **开发者模式**
3. 点击 **"加载已解压的扩展程序"**
4. 选择 `$BB/extension/` 目录
5. 确认列表中出现 **"Browser Bridge"** 且已启用

### 配置连接地址

Extension 默认连接 `ws://localhost:8765`。如果守护进程在远端机器：

**通过 Popup 配置（推荐）**：
1. 点击 Chrome 工具栏中的 Browser Bridge 图标
2. 在 Popup 中点击"添加预设"，填写名称和 `ws://<守护进程IP>:8765`
3. 点击该行即可切换并重新连接

**永久修改默认值**：
```javascript
// 编辑 $BB/extension/background.js 顶部
const DEFAULT_WS_URL = "ws://<守护进程IP>:8765";
// 修改后需在 chrome://extensions/ 刷新插件
```

---

## Step 5：配置 MCP（让 AI Agent 使用）

### 确认 MCP 依赖

```bash
pip3 install aiohttp   # mcp/server.py 依赖
```

### 将 MCP server 添加到 Claude 配置

**询问用户使用的是哪种 Claude 客户端**（CodeMaker/Claude Desktop/其他），然后对应配置：

**Claude Desktop** — 编辑 `~/.config/claude/claude_desktop_config.json`：

```json
{
  "mcpServers": {
    "browser-bridge": {
      "command": "python3",
      "args": ["<BB路径>/mcp/server.py"],
      "env": {
        "BROWSER_BRIDGE_HOST": "http://localhost:8766"
      }
    }
  }
}
```

**CodeMaker（mcp.json）** — 编辑项目的 `.codemaker/mcp.json` 或全局配置：

```json
{
  "mcpServers": {
    "browser-bridge": {
      "command": "python3",
      "args": ["<BB路径>/mcp/server.py"],
      "env": {
        "BROWSER_BRIDGE_HOST": "http://localhost:8766"
      }
    }
  }
}
```

如果守护进程在**远端机器**，将 `localhost` 替换为对应 IP/域名，并确保 8766 端口可访问：

```bash
# 检查端口连通性
nc -zv <远端IP> 8766
```

---

## Step 6：安装本 skill 到 Agent

将 skill 目录复制到用户的 skills 目录，让 Agent 以后能自动触发：

```bash
# 确认用户的 skills 目录（通常在以下位置之一）
ls ~/.claude/skills/agents-skills/ 2>/dev/null || echo "不存在"

# 创建目录并复制 skill
SKILLS_DIR=~/.claude/skills/agents-skills
mkdir -p $SKILLS_DIR/browser-bridge $SKILLS_DIR/add-browser-bridge

# 复制 browser-bridge 使用 skill
cp $BB/skills/browser-bridge/SKILL.md $SKILLS_DIR/browser-bridge/

# 复制 add-browser-bridge 安装 skill（本文件）
cp $BB/skills/add-browser-bridge/SKILL.md $SKILLS_DIR/add-browser-bridge/

echo "Skills 已安装到 $SKILLS_DIR"
ls $SKILLS_DIR/
```

> 安装后需重启 Agent 或重新加载 skills 配置才能生效。

---

## Step 7：验证完整连接

```bash
# Extension 连接后再次检查
curl http://localhost:8766/status
# 期望: {"daemon": "running", "extension": "connected", "pending_requests": 0}

# 列出当前标签页
curl http://localhost:8766/tabs
```

若 `extension` 仍是 `disconnected`：
- 检查 Extension 已加载且启用（`chrome://extensions/`）
- 检查 Popup 中 WS 地址与守护进程地址一致
- 查看日志：`tail -20 /tmp/browser-bridge.log`
- 在 Extension 详情页点击 **"service worker"** 查看 Console 日志
