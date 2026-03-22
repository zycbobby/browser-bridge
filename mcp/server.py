#!/usr/bin/env python3
"""
Browser Bridge MCP Server

Exposes Browser Bridge capabilities as MCP tools so AI agents can control
the user's Chrome browser without chrome-devtools.

Architecture:
  MCP Client (AI Agent)
      ↓ MCP stdio
  This MCP Server (mcp/server.py)
      ↓ HTTP :8766
  Browser Bridge Daemon (daemon/server.py)
      ↓ WebSocket :8765
  Chrome Extension
      ↓ chrome.* APIs
  Browser Tabs
"""

import json
import base64
import urllib.request
import urllib.error
from typing import Any, Optional

from mcp.server.fastmcp import FastMCP

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

DAEMON_BASE = "http://localhost:8766"

mcp = FastMCP(
    "browser-bridge",
    instructions=(
        "Control the user's Chrome browser through the Browser Bridge extension. "
        "The extension shares the user's login sessions, so you can interact with "
        "any website the user is already logged into. "
        "Always call `browser_status` first to verify the daemon and extension are connected. "
        "Use `browser_tabs` to list open tabs and get tab IDs before operating on them. "
        "For page reading, prefer mode='text' for AI consumption, mode='metadata' for quick page info."
    ),
)

# ---------------------------------------------------------------------------
# HTTP helper
# ---------------------------------------------------------------------------

def _http_get(path: str) -> dict:
    url = f"{DAEMON_BASE}{path}"
    try:
        with urllib.request.urlopen(url, timeout=10) as resp:
            return json.loads(resp.read())
    except urllib.error.URLError as e:
        return {"error": f"Daemon unreachable: {e}. Make sure the daemon is running: python3 daemon/server.py"}
    except Exception as e:
        return {"error": str(e)}


def _http_post(path: str, body: dict, timeout: int = 35) -> dict:
    url = f"{DAEMON_BASE}{path}"
    data = json.dumps(body).encode()
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except urllib.error.URLError as e:
        return {"error": f"Daemon unreachable: {e}. Make sure the daemon is running: python3 daemon/server.py"}
    except Exception as e:
        return {"error": str(e)}


# ---------------------------------------------------------------------------
# MCP Tools
# ---------------------------------------------------------------------------

@mcp.tool()
def browser_status() -> dict:
    """
    Check whether the Browser Bridge daemon and Chrome extension are running.
    Always call this first to verify the setup is working.
    Returns: daemon status, extension connection status, pending request count.
    """
    return _http_get("/status")


@mcp.tool()
def browser_tabs() -> dict:
    """
    List all open browser tabs with their IDs, titles, and URLs.
    Use this to discover tab IDs before calling other tools.
    Returns: list of tabs with id, title, url, active, windowId fields.
    """
    return _http_get("/tabs")


@mcp.tool()
def browser_tab_info(tab_id: int) -> dict:
    """
    Get detailed information about a specific browser tab.

    Args:
        tab_id: The tab ID (from browser_tabs).
    Returns: tab details including id, title, url, status, favicon.
    """
    return _http_get(f"/tabs/{tab_id}")


@mcp.tool()
def browser_navigate(url: str, tab_id: Optional[int] = None) -> dict:
    """
    Navigate a browser tab to a URL.
    If tab_id is omitted, navigates the active tab.

    Args:
        url: The URL to navigate to (must include http:// or https://).
        tab_id: Optional tab ID. If omitted, uses the active tab.
    Returns: navigation result with the final URL and title.
    """
    body: dict[str, Any] = {"url": url}
    if tab_id is not None:
        body["tabId"] = tab_id
    return _http_post("/navigate", body)


@mcp.tool()
def browser_new_tab(url: Optional[str] = None) -> dict:
    """
    Open a new browser tab, optionally navigating to a URL.

    Args:
        url: Optional URL to open in the new tab.
    Returns: new tab info including tab_id (use this for subsequent operations).
    """
    body: dict[str, Any] = {}
    if url:
        body["url"] = url
    return _http_post("/new-tab", body)


@mcp.tool()
def browser_read_page(
    tab_id: Optional[int] = None,
    mode: str = "text",
    selector: Optional[str] = None,
) -> dict:
    """
    Read content from a browser tab.

    Args:
        tab_id: Tab ID to read from. If omitted, reads the active tab.
        mode: Reading mode:
              - "text"     — Plain text content, best for AI reading (default)
              - "html"     — Raw innerHTML
              - "metadata" — Page title, URL, meta description, and links
        selector: Optional CSS selector to read only a specific element
                  (e.g., "table", "#main-content", "[data-testid='results']").
    Returns: page content in the requested format.
    """
    body: dict[str, Any] = {"mode": mode}
    if tab_id is not None:
        body["tabId"] = tab_id
    if selector:
        body["selector"] = selector
    return _http_post("/read-page", body)


@mcp.tool()
def browser_click(selector: str, tab_id: Optional[int] = None) -> dict:
    """
    Click an element on the page using a CSS selector.

    Args:
        selector: CSS selector for the element to click
                  (e.g., "button.submit", "#search-btn", "[data-testid='login']").
        tab_id: Tab ID. If omitted, uses the active tab.
    Returns: click result with success/error status.
    """
    body: dict[str, Any] = {"selector": selector}
    if tab_id is not None:
        body["tabId"] = tab_id
    return _http_post("/click", body)


@mcp.tool()
def browser_type(selector: str, text: str, tab_id: Optional[int] = None) -> dict:
    """
    Type text into an input field or textarea.
    Uses multi-strategy input (execCommand → React props → native setter)
    to work with both plain HTML and modern SPA frameworks (React, Vue, etc.).

    Args:
        selector: CSS selector for the input element
                  (e.g., "input[name='q']", "textarea", "#search-input").
        text: The text to type.
        tab_id: Tab ID. If omitted, uses the active tab.
    Returns: type result with success/error status.

    Note: If the target is a React/Vue SPA and auto-complete suggestions appear,
    prefer clicking the suggestion item instead of pressing Enter.
    """
    body: dict[str, Any] = {"selector": selector, "text": text}
    if tab_id is not None:
        body["tabId"] = tab_id
    return _http_post("/type", body)


@mcp.tool()
def browser_press_key(
    key: str,
    tab_id: Optional[int] = None,
    selector: Optional[str] = None,
) -> dict:
    """
    Press a keyboard key, optionally focused on a specific element.
    Common keys: Enter, Escape, Tab, ArrowDown, ArrowUp, Space, Backspace.

    Args:
        key: Key name (e.g., "Enter", "Escape", "Tab", "ArrowDown").
        tab_id: Tab ID. If omitted, uses the active tab.
        selector: Optional CSS selector to focus before pressing the key.
    Returns: key press result with success/error status.
    """
    body: dict[str, Any] = {"key": key}
    if tab_id is not None:
        body["tabId"] = tab_id
    if selector:
        body["selector"] = selector
    return _http_post("/press-key", body)


@mcp.tool()
def browser_scroll(
    direction: str = "down",
    amount: int = 500,
    tab_id: Optional[int] = None,
) -> dict:
    """
    Scroll the page in a given direction.

    Args:
        direction: Scroll direction — "up", "down", "top" (jump to top), "bottom" (jump to bottom).
        amount: Pixels to scroll for "up"/"down" directions (default: 500).
        tab_id: Tab ID. If omitted, uses the active tab.
    Returns: scroll result.

    Tip: After scrolling down on infinite-scroll pages, wait 1-2 seconds
    then call browser_read_page again to get the newly loaded content.
    """
    body: dict[str, Any] = {"direction": direction, "amount": amount}
    if tab_id is not None:
        body["tabId"] = tab_id
    return _http_post("/scroll", body)


@mcp.tool()
def browser_wait_for(
    selector: str,
    tab_id: Optional[int] = None,
    timeout_ms: int = 10000,
) -> dict:
    """
    Wait for a CSS selector to appear in the DOM.
    Useful after navigation or clicking to wait for content to load.

    Args:
        selector: CSS selector to wait for (e.g., ".results", "#content").
        tab_id: Tab ID. If omitted, uses the active tab.
        timeout_ms: Maximum wait time in milliseconds (default: 10000).
    Returns: success when element appears, or error if timeout is reached.
    """
    body: dict[str, Any] = {"selector": selector, "timeout": timeout_ms}
    if tab_id is not None:
        body["tabId"] = tab_id
    return _http_post("/wait", body, timeout=timeout_ms // 1000 + 10)


@mcp.tool()
def browser_screenshot(tab_id: Optional[int] = None) -> dict:
    """
    Take a screenshot of a browser tab.
    Returns the screenshot as a base64-encoded PNG image.

    Args:
        tab_id: Tab ID. If omitted, captures the active tab.
    Returns: dict with "image" key containing base64-encoded PNG data URL,
             or "error" key if the screenshot failed.

    Note: If you get an error after the extension was refreshed, first
    call browser_click or browser_read_page on the tab to re-activate
    the extension's permissions, then try again.
    """
    body: dict[str, Any] = {}
    if tab_id is not None:
        body["tabId"] = tab_id
    return _http_post("/screenshot", body, timeout=20)


@mcp.tool()
def browser_execute(script: str, tab_id: Optional[int] = None) -> dict:
    """
    Execute arbitrary JavaScript in a browser tab and return the result.
    The script runs in the page's context and has access to the DOM.

    Args:
        script: JavaScript code to execute. The return value must be JSON-serializable.
                Example: "document.querySelectorAll('a').length"
                Example: "window.scrollY"
        tab_id: Tab ID. If omitted, uses the active tab.
    Returns: dict with "result" key containing the script's return value.

    Warning: Some sites with strict CSP may block eval-based execution.
    In that case, prefer browser_click / browser_type / browser_read_page.
    """
    body: dict[str, Any] = {"script": script}
    if tab_id is not None:
        body["tabId"] = tab_id
    return _http_post("/execute", body)


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    mcp.run()
