#!/usr/bin/env python3
"""
Browser Bridge Daemon
- WebSocket server (port 8765): communicates with Chrome Extension
- HTTP API server (port 8766): serves CLI / Agent requests
"""

import asyncio
import json
import logging
import uuid
import time
import argparse
import signal
import sys
from typing import Optional

from aiohttp import web
import websockets
from websockets.asyncio.server import serve as ws_serve, ServerConnection

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("browser-bridge")

# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

# Connected extension websocket
ext_ws: Optional[ServerConnection] = None

# Pending requests: request_id -> Future
pending: dict[str, asyncio.Future] = {}

# Config
WS_PORT = 8765
HTTP_PORT = 8766
REQUEST_TIMEOUT = 30  # seconds


# ---------------------------------------------------------------------------
# WebSocket server  (Extension <-> Daemon)
# ---------------------------------------------------------------------------

async def ws_handler(websocket: ServerConnection):
    global ext_ws
    ext_ws = websocket
    remote = websocket.remote_address
    log.info(f"Extension connected from {remote}")

    try:
        async for raw in websocket:
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                log.warning(f"Invalid JSON from extension: {raw[:200]}")
                continue

            req_id = msg.get("id")
            if req_id and req_id in pending:
                pending[req_id].set_result(msg)
            else:
                log.debug(f"Unmatched message from extension: {msg}")
    except websockets.ConnectionClosed:
        log.info("Extension disconnected")
    finally:
        if ext_ws is websocket:
            ext_ws = None


async def send_to_extension(action: str, params: Optional[dict] = None, timeout: float = REQUEST_TIMEOUT) -> dict:
    """Send a request to the extension and wait for a response."""
    if ext_ws is None:
        return {"error": "Extension not connected"}

    req_id = str(uuid.uuid4())
    message = {"id": req_id, "action": action, "params": params or {}}

    future = asyncio.get_event_loop().create_future()
    pending[req_id] = future

    try:
        await ext_ws.send(json.dumps(message))
        result = await asyncio.wait_for(future, timeout=timeout)
        return result
    except asyncio.TimeoutError:
        return {"error": f"Request timed out after {timeout}s"}
    except websockets.ConnectionClosed:
        return {"error": "Extension disconnected during request"}
    finally:
        pending.pop(req_id, None)


# ---------------------------------------------------------------------------
# HTTP API  (CLI / Agent -> Daemon)
# ---------------------------------------------------------------------------

async def handle_status(request: web.Request) -> web.Response:
    """GET /status - Check daemon and extension status."""
    return web.json_response({
        "daemon": "running",
        "extension": "connected" if ext_ws else "disconnected",
        "pending_requests": len(pending),
    })


async def handle_tabs(request: web.Request) -> web.Response:
    """GET /tabs - List all open browser tabs."""
    result = await send_to_extension("list_tabs")
    return web.json_response(result)


async def handle_tab_info(request: web.Request) -> web.Response:
    """GET /tabs/{tab_id} - Get detailed info about a specific tab."""
    tab_id = int(request.match_info["tab_id"])
    result = await send_to_extension("get_tab_info", {"tabId": tab_id})
    return web.json_response(result)


async def handle_navigate(request: web.Request) -> web.Response:
    """POST /navigate - Navigate a tab to a URL."""
    body = await request.json()
    tab_id = body.get("tabId")
    url = body.get("url")
    if not url:
        return web.json_response({"error": "url is required"}, status=400)
    result = await send_to_extension("navigate", {"tabId": tab_id, "url": url})
    return web.json_response(result)


async def handle_new_tab(request: web.Request) -> web.Response:
    """POST /new-tab - Open a new tab, optionally with a URL."""
    body = await request.json()
    url = body.get("url")
    result = await send_to_extension("new_tab", {"url": url})
    return web.json_response(result)


async def handle_close_tab(request: web.Request) -> web.Response:
    """POST /close-tab - Close a tab."""
    body = await request.json()
    tab_id = body.get("tabId")
    result = await send_to_extension("close_tab", {"tabId": tab_id})
    return web.json_response(result)


async def handle_read_page(request: web.Request) -> web.Response:
    """POST /read-page - Read page content (text, HTML, or selected elements)."""
    body = await request.json()
    tab_id = body.get("tabId")
    selector = body.get("selector")  # optional CSS selector
    mode = body.get("mode", "text")  # text | html | metadata
    result = await send_to_extension("read_page", {
        "tabId": tab_id,
        "selector": selector,
        "mode": mode,
    })
    return web.json_response(result)


async def handle_execute(request: web.Request) -> web.Response:
    """POST /execute - Execute JavaScript in a tab."""
    body = await request.json()
    tab_id = body.get("tabId")
    script = body.get("script")
    if not script:
        return web.json_response({"error": "script is required"}, status=400)
    result = await send_to_extension("execute_script", {
        "tabId": tab_id,
        "script": script,
    })
    return web.json_response(result)


async def handle_click(request: web.Request) -> web.Response:
    """POST /click - Click an element on the page."""
    body = await request.json()
    tab_id = body.get("tabId")
    selector = body.get("selector")
    if not selector:
        return web.json_response({"error": "selector is required"}, status=400)
    result = await send_to_extension("click", {
        "tabId": tab_id,
        "selector": selector,
    })
    return web.json_response(result)


async def handle_type_text(request: web.Request) -> web.Response:
    """POST /type - Type text into an element."""
    body = await request.json()
    tab_id = body.get("tabId")
    selector = body.get("selector")
    text = body.get("text")
    if not selector or text is None:
        return web.json_response({"error": "selector and text are required"}, status=400)
    result = await send_to_extension("type_text", {
        "tabId": tab_id,
        "selector": selector,
        "text": text,
    })
    return web.json_response(result)


async def handle_press_key(request: web.Request) -> web.Response:
    """POST /press-key - Press a key on an element."""
    body = await request.json()
    tab_id = body.get("tabId")
    selector = body.get("selector")
    key = body.get("key")
    if not key:
        return web.json_response({"error": "key is required"}, status=400)
    result = await send_to_extension("press_key", {
        "tabId": tab_id,
        "selector": selector,
        "key": key,
    })
    return web.json_response(result)


async def _debugger_type(request: web.Request) -> web.Response:
    """POST /type-debugger - Type text using Chrome debugger protocol."""
    body = await request.json()
    tab_id = body.get("tabId")
    selector = body.get("selector")
    text = body.get("text")
    if not selector or text is None:
        return web.json_response({"error": "selector and text are required"}, status=400)
    result = await send_to_extension("type_text_debugger", {
        "tabId": tab_id,
        "selector": selector,
        "text": text,
    })
    return web.json_response(result)


async def _debugger_press(request: web.Request) -> web.Response:
    """POST /press-key-debugger - Press a key using Chrome debugger protocol."""
    body = await request.json()
    tab_id = body.get("tabId")
    key = body.get("key")
    if not key:
        return web.json_response({"error": "key is required"}, status=400)
    result = await send_to_extension("press_key_debugger", {
        "tabId": tab_id,
        "key": key,
    })
    return web.json_response(result)


async def handle_screenshot(request: web.Request) -> web.Response:
    """POST /screenshot - Take a screenshot of a tab."""
    body = await request.json()
    tab_id = body.get("tabId")
    result = await send_to_extension("screenshot", {"tabId": tab_id}, timeout=15)
    return web.json_response(result)


async def handle_scroll(request: web.Request) -> web.Response:
    """POST /scroll - Scroll the page."""
    body = await request.json()
    tab_id = body.get("tabId")
    direction = body.get("direction", "down")  # up | down | top | bottom
    amount = body.get("amount", 500)  # pixels
    result = await send_to_extension("scroll", {
        "tabId": tab_id,
        "direction": direction,
        "amount": amount,
    })
    return web.json_response(result)


async def handle_wait(request: web.Request) -> web.Response:
    """POST /wait - Wait for a selector to appear."""
    body = await request.json()
    tab_id = body.get("tabId")
    selector = body.get("selector")
    timeout_ms = body.get("timeout", 10000)
    if not selector:
        return web.json_response({"error": "selector is required"}, status=400)
    result = await send_to_extension("wait_for_selector", {
        "tabId": tab_id,
        "selector": selector,
        "timeout": timeout_ms,
    }, timeout=timeout_ms / 1000 + 5)
    return web.json_response(result)


async def _debug_test(request: web.Request) -> web.Response:
    body = await request.json()
    tab_id = body.get("tabId")
    result = await send_to_extension("debug_test", {"tabId": tab_id})
    return web.json_response(result)


# ---------------------------------------------------------------------------
# Server lifecycle
# ---------------------------------------------------------------------------

def create_http_app() -> web.Application:
    app = web.Application()
    app.router.add_get("/status", handle_status)
    app.router.add_get("/tabs", handle_tabs)
    app.router.add_get("/tabs/{tab_id}", handle_tab_info)
    app.router.add_post("/navigate", handle_navigate)
    app.router.add_post("/new-tab", handle_new_tab)
    app.router.add_post("/close-tab", handle_close_tab)
    app.router.add_post("/read-page", handle_read_page)
    app.router.add_post("/execute", handle_execute)
    app.router.add_post("/click", handle_click)
    app.router.add_post("/type", handle_type_text)
    app.router.add_post("/press-key", handle_press_key)
    app.router.add_post("/type-debugger", lambda r: _debugger_type(r))
    app.router.add_post("/press-key-debugger", lambda r: _debugger_press(r))
    app.router.add_post("/debug-test", lambda r: _debug_test(r))
    app.router.add_post("/screenshot", handle_screenshot)
    app.router.add_post("/scroll", handle_scroll)
    app.router.add_post("/wait", handle_wait)
    return app


async def main(ws_port: int, http_port: int):
    log.info(f"Starting Browser Bridge Daemon")
    log.info(f"  WebSocket server: ws://localhost:{ws_port}")
    log.info(f"  HTTP API server:  http://localhost:{http_port}")

    # Start WebSocket server
    ws_server = await ws_serve(ws_handler, "localhost", ws_port)
    log.info(f"WebSocket server listening on port {ws_port}")

    # Start HTTP server
    app = create_http_app()
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "localhost", http_port)
    await site.start()
    log.info(f"HTTP API server listening on port {http_port}")

    # Wait forever
    stop = asyncio.get_event_loop().create_future()

    def _signal_handler():
        if not stop.done():
            stop.set_result(None)

    loop = asyncio.get_event_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, _signal_handler)

    try:
        await stop
    finally:
        log.info("Shutting down...")
        ws_server.close()
        await ws_server.wait_closed()
        await runner.cleanup()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Browser Bridge Daemon")
    parser.add_argument("--ws-port", type=int, default=WS_PORT, help=f"WebSocket port (default: {WS_PORT})")
    parser.add_argument("--http-port", type=int, default=HTTP_PORT, help=f"HTTP API port (default: {HTTP_PORT})")
    args = parser.parse_args()

    try:
        asyncio.run(main(args.ws_port, args.http_port))
    except KeyboardInterrupt:
        pass
