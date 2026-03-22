#!/usr/bin/env python3
"""
Browser Bridge CLI - Control Chrome from the command line.

Usage:
    browser-cli status                         Check daemon & extension status
    browser-cli tabs                           List all open tabs
    browser-cli tab <tab_id>                   Get info about a tab
    browser-cli navigate <url> [--tab <id>]    Navigate to a URL
    browser-cli new-tab [<url>]                Open a new tab
    browser-cli close-tab [--tab <id>]         Close a tab
    browser-cli read [--tab <id>] [--selector <sel>] [--mode text|html|metadata]
    browser-cli exec <script> [--tab <id>]     Execute JavaScript
    browser-cli click <selector> [--tab <id>]  Click an element
    browser-cli type <selector> <text> [--tab <id>]  Type text into an element
    browser-cli screenshot [--tab <id>] [--output <file>]  Take a screenshot
    browser-cli scroll [--tab <id>] [--direction up|down|top|bottom] [--amount <px>]
    browser-cli wait <selector> [--tab <id>] [--timeout <ms>]
"""

import argparse
import base64
import json
import sys
import urllib.request
import urllib.error

DAEMON_URL = "http://localhost:8766"


def api_get(path: str) -> dict:
    try:
        req = urllib.request.Request(f"{DAEMON_URL}{path}")
        with urllib.request.urlopen(req, timeout=35) as resp:
            return json.loads(resp.read())
    except urllib.error.URLError as e:
        return {"error": f"Cannot connect to daemon: {e.reason}"}
    except Exception as e:
        return {"error": str(e)}


def api_post(path: str, data: dict) -> dict:
    try:
        body = json.dumps(data).encode()
        req = urllib.request.Request(
            f"{DAEMON_URL}{path}",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=35) as resp:
            return json.loads(resp.read())
    except urllib.error.URLError as e:
        return {"error": f"Cannot connect to daemon: {e.reason}"}
    except Exception as e:
        return {"error": str(e)}


def print_json(data: dict):
    print(json.dumps(data, indent=2, ensure_ascii=False))


def cmd_status(args):
    print_json(api_get("/status"))


def cmd_tabs(args):
    result = api_get("/tabs")
    if "error" in result:
        print_json(result)
        return
    tabs = result.get("result", result).get("tabs", [])
    if not tabs:
        print("No tabs found")
        return
    for t in tabs:
        active = "*" if t.get("active") else " "
        print(f"  {active} [{t['id']}] {t.get('title', '(no title)')}")
        print(f"         {t.get('url', '')}")


def cmd_tab(args):
    print_json(api_get(f"/tabs/{args.tab_id}"))


def cmd_new_tab(args):
    data = {}
    if args.url:
        data["url"] = args.url
    print_json(api_post("/new-tab", data))


def cmd_close_tab(args):
    data = {}
    if args.tab:
        data["tabId"] = args.tab
    result = api_post("/close-tab", data)
    inner = result.get("result", result)
    if inner.get("closed"):
        print(f"Closed tab [{inner.get('id')}] {inner.get('title', '')}")
    else:
        print_json(result)


def cmd_navigate(args):
    data = {"url": args.url}
    if args.tab:
        data["tabId"] = args.tab
    print_json(api_post("/navigate", data))


def cmd_read(args):
    data = {"mode": args.mode}
    if args.tab:
        data["tabId"] = args.tab
    if args.selector:
        data["selector"] = args.selector
    result = api_post("/read-page", data)

    # For text mode, print text directly instead of JSON
    inner = result.get("result", result)
    if args.mode == "text" and "text" in inner:
        print(inner["text"])
    else:
        print_json(result)


def cmd_exec(args):
    data = {"script": args.script}
    if args.tab:
        data["tabId"] = args.tab
    print_json(api_post("/execute", data))


def cmd_click(args):
    data = {"selector": args.selector}
    if args.tab:
        data["tabId"] = args.tab
    print_json(api_post("/click", data))


def cmd_type(args):
    data = {"selector": args.selector, "text": args.text}
    if args.tab:
        data["tabId"] = args.tab
    print_json(api_post("/type", data))


def cmd_press_key(args):
    data = {"key": args.key}
    if args.tab:
        data["tabId"] = args.tab
    if args.selector:
        data["selector"] = args.selector
    print_json(api_post("/press-key", data))


def cmd_screenshot(args):
    data = {}
    if args.tab:
        data["tabId"] = args.tab
    result = api_post("/screenshot", data)

    inner = result.get("result", result)
    if "screenshot" in inner:
        # Extract base64 data from data URL
        data_url = inner["screenshot"]
        b64 = data_url.split(",", 1)[-1] if "," in data_url else data_url
        img_data = base64.b64decode(b64)

        output = args.output or "screenshot.png"
        with open(output, "wb") as f:
            f.write(img_data)
        print(f"Screenshot saved to {output} ({len(img_data)} bytes)")
    else:
        print_json(result)


def cmd_scroll(args):
    data = {"direction": args.direction, "amount": args.amount}
    if args.tab:
        data["tabId"] = args.tab
    print_json(api_post("/scroll", data))


def cmd_wait(args):
    data = {"selector": args.selector, "timeout": args.timeout}
    if args.tab:
        data["tabId"] = args.tab
    print_json(api_post("/wait", data))


def main():
    parser = argparse.ArgumentParser(
        prog="browser-cli",
        description="Browser Bridge CLI - Control Chrome from the command line",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # status
    sub.add_parser("status", help="Check daemon & extension status")

    # tabs
    sub.add_parser("tabs", help="List all open tabs")

    # tab
    p = sub.add_parser("tab", help="Get info about a specific tab")
    p.add_argument("tab_id", type=int)

    # new-tab
    p = sub.add_parser("new-tab", help="Open a new tab")
    p.add_argument("url", nargs="?", help="URL to open (optional)")

    # close-tab
    p = sub.add_parser("close-tab", help="Close a tab")
    p.add_argument("--tab", type=int, help="Tab ID (default: active tab)")

    # navigate
    p = sub.add_parser("navigate", help="Navigate to a URL")
    p.add_argument("url")
    p.add_argument("--tab", type=int, help="Tab ID (default: active tab)")

    # read
    p = sub.add_parser("read", help="Read page content")
    p.add_argument("--tab", type=int, help="Tab ID (default: active tab)")
    p.add_argument("--selector", "-s", help="CSS selector")
    p.add_argument(
        "--mode", "-m", choices=["text", "html", "metadata"], default="text"
    )

    # exec
    p = sub.add_parser("exec", help="Execute JavaScript in a tab")
    p.add_argument("script", help="JavaScript code to execute")
    p.add_argument("--tab", type=int, help="Tab ID (default: active tab)")

    # click
    p = sub.add_parser("click", help="Click an element")
    p.add_argument("selector", help="CSS selector")
    p.add_argument("--tab", type=int, help="Tab ID (default: active tab)")

    # type
    p = sub.add_parser("type", help="Type text into an element")
    p.add_argument("selector", help="CSS selector")
    p.add_argument("text", help="Text to type")
    p.add_argument("--tab", type=int, help="Tab ID (default: active tab)")

    # press-key
    p = sub.add_parser("press-key", help="Press a key")
    p.add_argument("key", help="Key to press (e.g. Enter, Escape, Tab)")
    p.add_argument("--tab", type=int, help="Tab ID (default: active tab)")
    p.add_argument("--selector", "-s", help="CSS selector (default: active element)")

    # screenshot
    p = sub.add_parser("screenshot", help="Take a screenshot")
    p.add_argument("--tab", type=int, help="Tab ID (default: active tab)")
    p.add_argument("--output", "-o", help="Output file (default: screenshot.png)")

    # scroll
    p = sub.add_parser("scroll", help="Scroll the page")
    p.add_argument("--tab", type=int, help="Tab ID (default: active tab)")
    p.add_argument(
        "--direction",
        "-d",
        choices=["up", "down", "top", "bottom"],
        default="down",
    )
    p.add_argument("--amount", "-a", type=int, default=500, help="Pixels to scroll")

    # wait
    p = sub.add_parser("wait", help="Wait for a selector to appear")
    p.add_argument("selector", help="CSS selector")
    p.add_argument("--tab", type=int, help="Tab ID (default: active tab)")
    p.add_argument("--timeout", type=int, default=10000, help="Timeout in ms")

    args = parser.parse_args()

    commands = {
        "status": cmd_status,
        "tabs": cmd_tabs,
        "tab": cmd_tab,
        "new-tab": cmd_new_tab,
        "close-tab": cmd_close_tab,
        "navigate": cmd_navigate,
        "read": cmd_read,
        "exec": cmd_exec,
        "click": cmd_click,
        "type": cmd_type,
        "press-key": cmd_press_key,
        "screenshot": cmd_screenshot,
        "scroll": cmd_scroll,
        "wait": cmd_wait,
    }

    commands[args.command](args)


if __name__ == "__main__":
    main()
