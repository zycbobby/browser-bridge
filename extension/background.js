/**
 * Browser Bridge - Background Service Worker
 *
 * Maintains a WebSocket connection to the local daemon and dispatches
 * commands to browser tabs via chrome.tabs / chrome.scripting APIs.
 */

const DEFAULT_WS_URL = "ws://localhost:8765";
const RECONNECT_DELAY = 3000; // ms

let ws = null;
let reconnectTimer = null;
let currentWsUrl = DEFAULT_WS_URL; // active endpoint, overridable via popup

// ---------------------------------------------------------------------------
// Storage helpers
// ---------------------------------------------------------------------------

/** Load the persisted active URL (falls back to DEFAULT_WS_URL). */
async function loadActiveUrl() {
  return new Promise((resolve) => {
    chrome.storage.local.get("activeUrl", (data) => {
      resolve(data.activeUrl || DEFAULT_WS_URL);
    });
  });
}

// ---------------------------------------------------------------------------
// WebSocket connection management
// ---------------------------------------------------------------------------

function connect() {
  if (ws && ws.readyState === WebSocket.OPEN) return;

  console.log("[BrowserBridge] Connecting to daemon:", currentWsUrl);
  ws = new WebSocket(currentWsUrl);

  ws.onopen = () => {
    console.log("[BrowserBridge] Connected to daemon");
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
  };

  ws.onmessage = async (event) => {
    let msg;
    try {
      msg = JSON.parse(event.data);
    } catch (e) {
      console.error("[BrowserBridge] Invalid message:", event.data);
      return;
    }
    const { id, action, params } = msg;
    if (!id || !action) return;

    try {
      const result = await dispatch(action, params || {});
      send({ id, result });
    } catch (err) {
      send({ id, error: err.message || String(err) });
    }
  };

  ws.onclose = () => {
    console.log("[BrowserBridge] Disconnected from daemon, retrying...");
    ws = null;
    scheduleReconnect();
  };

  ws.onerror = (err) => {
    console.error("[BrowserBridge] WebSocket error:", err);
    ws?.close();
  };
}

function scheduleReconnect() {
  if (reconnectTimer) return;
  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    connect();
  }, RECONNECT_DELAY);
}

function send(msg) {
  if (ws && ws.readyState === WebSocket.OPEN) {
    ws.send(JSON.stringify(msg));
  }
}

// ---------------------------------------------------------------------------
// Command dispatcher
// ---------------------------------------------------------------------------

async function dispatch(action, params) {
  switch (action) {
    case "list_tabs":
      return await listTabs();
    case "new_tab":
      return await newTab(params.url);
    case "close_tab":
      return await closeTab(params.tabId);
    case "get_tab_info":
      return await getTabInfo(params.tabId);
    case "navigate":
      return await navigate(params.tabId, params.url);
    case "read_page":
      return await readPage(params.tabId, params.selector, params.mode);
    case "execute_script":
      return await executeScript(params.tabId, params.script);
    case "fetch_in_page":
      return await fetchInPage(params.tabId, params.url, params.options);
    case "click":
      return await clickElement(params.tabId, params.selector);
    case "type_text":
      return await typeText(params.tabId, params.selector, params.text);
    case "type_text_debugger":
      return await typeTextDebugger(params.tabId, params.selector, params.text);
    case "debug_test":
      return await debugTest(params.tabId);
    case "press_key":
      return await pressKey(params.tabId, params.selector, params.key);
    case "press_key_debugger":
      return await pressKeyDebugger(params.tabId, params.key);
    case "screenshot":
      return await takeScreenshot(params.tabId);
    case "scroll":
      return await scrollPage(params.tabId, params.direction, params.amount);
    case "wait_for_selector":
      return await waitForSelector(
        params.tabId,
        params.selector,
        params.timeout
      );
    default:
      throw new Error(`Unknown action: ${action}`);
  }
}

// ---------------------------------------------------------------------------
// Action implementations
// ---------------------------------------------------------------------------

/** Resolve tabId: use provided value, or fall back to current active tab. */
async function resolveTabId(tabId) {
  if (tabId) return tabId;
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  if (!tab) throw new Error("No active tab found");
  return tab.id;
}

async function listTabs() {
  const tabs = await chrome.tabs.query({});
  return {
    tabs: tabs.map((t) => ({
      id: t.id,
      url: t.url,
      title: t.title,
      active: t.active,
      windowId: t.windowId,
      status: t.status,
      favIconUrl: t.favIconUrl,
    })),
  };
}

async function newTab(url) {
  const opts = { active: true };
  if (url) opts.url = url;
  const tab = await chrome.tabs.create(opts);
  return { id: tab.id, url: tab.url || url, title: tab.title };
}

async function closeTab(tabId) {
  const id = await resolveTabId(tabId);
  const tab = await chrome.tabs.get(id);
  const info = { id: tab.id, url: tab.url, title: tab.title };
  await chrome.tabs.remove(id);
  return { closed: true, ...info };
}

async function getTabInfo(tabId) {
  const id = await resolveTabId(tabId);
  const tab = await chrome.tabs.get(id);
  return {
    id: tab.id,
    url: tab.url,
    title: tab.title,
    active: tab.active,
    windowId: tab.windowId,
    status: tab.status,
  };
}

async function navigate(tabId, url) {
  const id = await resolveTabId(tabId);
  const tab = await chrome.tabs.update(id, { url });
  return { id: tab.id, url: tab.url, title: tab.title };
}

async function readPage(tabId, selector, mode = "text") {
  const id = await resolveTabId(tabId);

  const results = await chrome.scripting.executeScript({
    target: { tabId: id },
    func: (sel, m) => {
      if (m === "metadata") {
        return {
          title: document.title,
          url: location.href,
          description:
            document
              .querySelector('meta[name="description"]')
              ?.getAttribute("content") || "",
          links: Array.from(document.querySelectorAll("a[href]"))
            .slice(0, 50)
            .map((a) => ({ text: a.textContent?.trim(), href: a.href })),
        };
      }

      const root = sel ? document.querySelector(sel) : document.body;
      if (!root) return { error: `Selector not found: ${sel}` };

      if (m === "html") {
        return { html: root.innerHTML.substring(0, 100000) };
      }
      // text mode (default)
      return { text: root.innerText.substring(0, 100000) };
    },
    args: [selector, mode],
  });

  return results[0]?.result || { error: "No result" };
}

async function executeScript(tabId, script) {
  const id = await resolveTabId(tabId);

  const results = await chrome.scripting.executeScript({
    target: { tabId: id },
    func: (code) => {
      try {
        // Use indirect eval to run in global scope
        const result = (0, eval)(code);
        // Try to serialize
        if (result === undefined) return { result: "undefined" };
        if (result === null) return { result: "null" };
        try {
          return { result: JSON.parse(JSON.stringify(result)) };
        } catch {
          return { result: String(result) };
        }
      } catch (err) {
        return { error: err.message };
      }
    },
    args: [script],
  });

  return results[0]?.result || { error: "No result" };
}

async function clickElement(tabId, selector) {
  const id = await resolveTabId(tabId);

  const results = await chrome.scripting.executeScript({
    target: { tabId: id },
    func: (sel) => {
      const el = document.querySelector(sel);
      if (!el) return { error: `Element not found: ${sel}` };
      el.click();
      return { clicked: sel, tagName: el.tagName.toLowerCase() };
    },
    args: [selector],
  });

  return results[0]?.result || { error: "No result" };
}

async function typeText(tabId, selector, text) {
  const id = await resolveTabId(tabId);

  const results = await chrome.scripting.executeScript({
    target: { tabId: id },
    func: (sel, txt) => {
      const el = document.querySelector(sel);
      if (!el) return { error: `Element not found: ${sel}` };
      el.focus();
      el.click();

      // Find React internal props on the element or its ancestors
      function getReactProps(node) {
        for (let n = node; n; n = n.parentElement) {
          const key = Object.keys(n).find(k => k.startsWith('__reactProps$'));
          if (key && n[key]?.onChange) return { node: n, props: n[key] };
        }
        return null;
      }

      // Method 1: execCommand (works for many apps)
      el.select?.();
      document.execCommand('selectAll', false, null);
      document.execCommand('delete', false, null);
      const ok = document.execCommand('insertText', false, txt);
      if (ok && el.value === txt) {
        return { typed: txt.length, selector: sel, method: "execCommand" };
      }

      // Method 2: React onChange via __reactProps$
      const reactInfo = getReactProps(el);
      if (reactInfo) {
        const nativeSetter = Object.getOwnPropertyDescriptor(
          window.HTMLInputElement.prototype, 'value'
        )?.set;
        if (nativeSetter) {
          nativeSetter.call(el, txt);
        } else {
          el.value = txt;
        }
        // Trigger React's onChange
        reactInfo.props.onChange({ target: el, currentTarget: el });
        return { typed: txt.length, selector: sel, method: "reactProps" };
      }

      // Method 3: nativeSetter + InputEvent
      const nativeSetter = Object.getOwnPropertyDescriptor(
        window.HTMLInputElement.prototype, 'value'
      )?.set || Object.getOwnPropertyDescriptor(
        window.HTMLTextAreaElement.prototype, 'value'
      )?.set;

      if (nativeSetter) {
        nativeSetter.call(el, '');
        el.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "deleteContentBackward" }));
      }

      for (let i = 0; i < txt.length; i++) {
        const char = txt[i];
        el.dispatchEvent(new KeyboardEvent("keydown", { key: char, bubbles: true }));
        if (nativeSetter) {
          nativeSetter.call(el, txt.substring(0, i + 1));
        } else {
          el.value = txt.substring(0, i + 1);
        }
        el.dispatchEvent(new InputEvent("input", { bubbles: true, data: char, inputType: "insertText" }));
        el.dispatchEvent(new KeyboardEvent("keyup", { key: char, bubbles: true }));
      }

      el.dispatchEvent(new Event("change", { bubbles: true }));
      return { typed: txt.length, selector: sel, method: "nativeSetter" };
    },
    args: [selector, text],
  });

  return results[0]?.result || { error: "No result" };
}

async function pressKey(tabId, selector, key) {
  const id = await resolveTabId(tabId);

  const results = await chrome.scripting.executeScript({
    target: { tabId: id },
    func: (sel, k) => {
      const el = sel ? document.querySelector(sel) : document.activeElement;
      if (!el) return { error: `Element not found: ${sel || "activeElement"}` };
      el.focus();

      const keyCode = k === "Enter" ? 13 : k === "Escape" ? 27 : k === "Tab" ? 9 : k.charCodeAt(0);
      const code = k === "Enter" ? "Enter" : k === "Escape" ? "Escape" : k === "Tab" ? "Tab" : `Key${k.toUpperCase()}`;
      const baseOpts = { key: k, code, keyCode, which: keyCode, bubbles: true, cancelable: true };

      el.dispatchEvent(new KeyboardEvent("keydown", baseOpts));
      el.dispatchEvent(new KeyboardEvent("keypress", baseOpts));
      el.dispatchEvent(new KeyboardEvent("keyup", baseOpts));

      // Also try React's onKeyDown handler
      function getReactProps(node) {
        for (let n = node; n; n = n.parentElement) {
          const key = Object.keys(n).find(k => k.startsWith('__reactProps$'));
          if (key) return { node: n, props: n[key] };
        }
        return null;
      }
      const reactInfo = getReactProps(el);
      let usedReact = false;
      if (reactInfo?.props?.onKeyDown) {
        reactInfo.props.onKeyDown({ key: k, keyCode, which: keyCode, code, preventDefault: () => {}, stopPropagation: () => {}, target: el, currentTarget: el, nativeEvent: new KeyboardEvent("keydown", baseOpts) });
        usedReact = true;
      }

      // Submit form if Enter
      if (k === "Enter") {
        const form = el.closest("form");
        if (form) form.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
      }

      return { pressed: k, selector: sel || "activeElement", reactProps: usedReact };
    },
    args: [selector, key],
  });

  return results[0]?.result || { error: "No result" };
}

async function takeScreenshot(tabId) {
  const id = await resolveTabId(tabId);
  const tab = await chrome.tabs.get(id);

  // Capture the visible area of the tab's window
  const dataUrl = await chrome.tabs.captureVisibleTab(tab.windowId, {
    format: "png",
  });
  return { screenshot: dataUrl };
}

async function scrollPage(tabId, direction = "down", amount = 500) {
  const id = await resolveTabId(tabId);

  const results = await chrome.scripting.executeScript({
    target: { tabId: id },
    func: (dir, amt) => {
      switch (dir) {
        case "up":
          window.scrollBy(0, -amt);
          break;
        case "down":
          window.scrollBy(0, amt);
          break;
        case "top":
          window.scrollTo(0, 0);
          break;
        case "bottom":
          window.scrollTo(0, document.body.scrollHeight);
          break;
      }
      return {
        scrollY: window.scrollY,
        scrollHeight: document.body.scrollHeight,
        viewportHeight: window.innerHeight,
      };
    },
    args: [direction, amount],
  });

  return results[0]?.result || { error: "No result" };
}

async function waitForSelector(tabId, selector, timeout = 10000) {
  const id = await resolveTabId(tabId);

  const results = await chrome.scripting.executeScript({
    target: { tabId: id },
    func: (sel, ms) => {
      return new Promise((resolve) => {
        // Check immediately
        if (document.querySelector(sel)) {
          resolve({ found: true, selector: sel });
          return;
        }
        // Observe DOM mutations
        const observer = new MutationObserver(() => {
          if (document.querySelector(sel)) {
            observer.disconnect();
            clearTimeout(timer);
            resolve({ found: true, selector: sel });
          }
        });
        observer.observe(document.body, { childList: true, subtree: true });

        const timer = setTimeout(() => {
          observer.disconnect();
          resolve({ found: false, selector: sel, error: "Timeout" });
        }, ms);
      });
    },
    args: [selector, timeout],
  });

  return results[0]?.result || { error: "No result" };
}

// ---------------------------------------------------------------------------
// Debugger-based input (uses Chrome DevTools Protocol for true key events)
// ---------------------------------------------------------------------------

async function withDebugger(tabId, fn) {
  const target = { tabId };
  console.log("[BrowserBridge] debugger attach to tab:", tabId);
  await chrome.debugger.attach(target, "1.3");
  try {
    return await fn(target);
  } finally {
    await chrome.debugger.detach(target).catch(() => {});
  }
}

async function debugTest(tabId) {
  const id = await resolveTabId(tabId);
  const tab = await chrome.tabs.get(id);
  try {
    const target = { tabId: id };
    await chrome.debugger.attach(target, "1.3");
    await chrome.debugger.detach(target);
    return { success: true, tabId: id, url: tab.url };
  } catch (err) {
    return { error: err.message, tabId: id, url: tab.url, type: typeof id };
  }
}

function cdpSend(target, method, params = {}) {
  return chrome.debugger.sendCommand(target, method, params);
}

async function typeTextDebugger(tabId, selector, text) {
  const id = await resolveTabId(tabId);
  console.log("[BrowserBridge] typeTextDebugger resolved tabId:", id);

  // First focus the element via scripting
  await chrome.scripting.executeScript({
    target: { tabId: id },
    func: (sel) => {
      const el = document.querySelector(sel);
      if (el) { el.focus(); el.click(); }
    },
    args: [selector],
  });

  return await withDebugger(id, async (target) => {
    for (const char of text) {
      await cdpSend(target, "Input.dispatchKeyEvent", {
        type: "keyDown",
        key: char,
        text: char,
      });
      await cdpSend(target, "Input.dispatchKeyEvent", {
        type: "keyUp",
        key: char,
      });
    }
    return { typed: text.length, selector, method: "debugger", tabId: id };
  });
}

async function pressKeyDebugger(tabId, key) {
  const id = await resolveTabId(tabId);
  console.log("[BrowserBridge] pressKeyDebugger resolved tabId:", id);
  const keyMap = {
    Enter: { key: "Enter", code: "Enter", windowsVirtualKeyCode: 13 },
    Escape: { key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 },
    Tab: { key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 },
    Backspace: { key: "Backspace", code: "Backspace", windowsVirtualKeyCode: 8 },
  };
  const info = keyMap[key] || { key, code: `Key${key.toUpperCase()}`, windowsVirtualKeyCode: key.charCodeAt(0) };

  return await withDebugger(id, async (target) => {
    await cdpSend(target, "Input.dispatchKeyEvent", {
      type: "keyDown",
      ...info,
    });
    await cdpSend(target, "Input.dispatchKeyEvent", {
      type: "keyUp",
      ...info,
    });
    return { pressed: key, method: "debugger" };
  });
}

// ---------------------------------------------------------------------------
// Bootstrap
// ---------------------------------------------------------------------------

// ---------------------------------------------------------------------------
// Message handler from popup
// ---------------------------------------------------------------------------

chrome.runtime.onMessage.addListener((msg, _sender, sendResponse) => {
  if (msg.type === "GET_STATUS") {
    const s = ws ? ["CONNECTING", "OPEN", "CLOSING", "CLOSED"][ws.readyState] : "CLOSED";
    sendResponse({ wsState: s, url: currentWsUrl });
    return true;
  }

  if (msg.type === "SET_WS_URL") {
    const newUrl = msg.url || DEFAULT_WS_URL;
    if (newUrl === currentWsUrl && ws && ws.readyState === WebSocket.OPEN) {
      sendResponse({ wsState: "OPEN", url: currentWsUrl });
      return true;
    }
    // Disconnect current and reconnect to new URL
    currentWsUrl = newUrl;
    if (reconnectTimer) { clearTimeout(reconnectTimer); reconnectTimer = null; }
    if (ws) { ws.onclose = null; ws.close(); ws = null; }
    connect();
    const s = ws ? ["CONNECTING", "OPEN", "CLOSING", "CLOSED"][ws.readyState] : "CONNECTING";
    sendResponse({ wsState: s, url: currentWsUrl });
    return true;
  }
});

// Connect immediately on load (using stored URL if available)
loadActiveUrl().then((url) => {
  currentWsUrl = url;
  connect();
});

// Service workers can be suspended; use alarms to keep alive
chrome.alarms.create("keepAlive", { periodInMinutes: 0.4 });
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === "keepAlive") {
    connect(); // reconnect if disconnected
  }
});

console.log("[BrowserBridge] Service worker loaded");
