/**
 * Browser Bridge - Popup Script
 *
 * Manages WebSocket endpoint presets and communicates with the background
 * service worker via chrome.runtime.sendMessage.
 */

const DEFAULT_PRESETS = [
  { name: "本地", url: "ws://localhost:8765" },
];

// ---------------------------------------------------------------------------
// Storage helpers
// ---------------------------------------------------------------------------

async function loadState() {
  return new Promise((resolve) => {
    chrome.storage.local.get(["presets", "activeUrl"], (data) => {
      const presets = data.presets || DEFAULT_PRESETS;
      const activeUrl = data.activeUrl || "ws://localhost:8765";
      resolve({ presets, activeUrl });
    });
  });
}

async function saveState(presets, activeUrl) {
  return new Promise((resolve) => {
    chrome.storage.local.set({ presets, activeUrl }, resolve);
  });
}

// ---------------------------------------------------------------------------
// UI rendering
// ---------------------------------------------------------------------------

let state = { presets: [], activeUrl: "" };

function renderPresets() {
  const list = document.getElementById("presets-list");
  list.innerHTML = "";

  if (state.presets.length === 0) {
    list.innerHTML = '<div style="color:#555;font-size:12px;text-align:center;padding:8px 0;">暂无预设，请在下方添加</div>';
    return;
  }

  state.presets.forEach((preset, idx) => {
    const isActive = preset.url === state.activeUrl;
    const item = document.createElement("div");
    item.className = "preset-item" + (isActive ? " active" : "");
    item.innerHTML = `
      <div class="preset-radio"></div>
      <div class="preset-info">
        <div class="preset-name">${escapeHtml(preset.name)}</div>
        <div class="preset-url">${escapeHtml(preset.url)}</div>
      </div>
      <button class="preset-del" data-idx="${idx}" title="删除">✕</button>
    `;

    // Click to select (not on delete button)
    item.addEventListener("click", (e) => {
      if (e.target.classList.contains("preset-del")) return;
      selectPreset(idx);
    });

    // Delete button
    item.querySelector(".preset-del").addEventListener("click", (e) => {
      e.stopPropagation();
      deletePreset(idx);
    });

    list.appendChild(item);
  });
}

function updateStatusUI(wsState) {
  const dot = document.getElementById("status-dot");
  const text = document.getElementById("status-text");
  const info = document.getElementById("current-info");

  dot.className = "dot";
  if (wsState === "OPEN") {
    dot.classList.add("connected");
    text.textContent = "已连接";
  } else if (wsState === "CONNECTING") {
    dot.classList.add("connecting");
    text.textContent = "连接中…";
  } else {
    dot.classList.add("error");
    text.textContent = "未连接";
  }

  info.innerHTML = `当前端点：<span>${escapeHtml(state.activeUrl)}</span>`;
}

// ---------------------------------------------------------------------------
// Actions
// ---------------------------------------------------------------------------

async function selectPreset(idx) {
  const preset = state.presets[idx];
  if (!preset) return;
  state.activeUrl = preset.url;
  await saveState(state.presets, state.activeUrl);
  renderPresets();

  // Tell background to reconnect with the new URL
  chrome.runtime.sendMessage({ type: "SET_WS_URL", url: preset.url }, (resp) => {
    const wsState = resp?.wsState || "CLOSED";
    updateStatusUI(wsState);
  });
}

async function deletePreset(idx) {
  const removed = state.presets.splice(idx, 1)[0];
  // If we deleted the active one, fall back to first preset or default
  if (removed.url === state.activeUrl) {
    state.activeUrl = state.presets[0]?.url || "ws://localhost:8765";
    await saveState(state.presets, state.activeUrl);
    chrome.runtime.sendMessage({ type: "SET_WS_URL", url: state.activeUrl });
  } else {
    await saveState(state.presets, state.activeUrl);
  }
  renderPresets();
}

async function addPreset() {
  const nameEl = document.getElementById("new-name");
  const urlEl = document.getElementById("new-url");
  const name = nameEl.value.trim();
  const url = urlEl.value.trim();

  if (!name) { nameEl.focus(); return; }
  if (!url || !url.startsWith("ws")) {
    urlEl.focus();
    urlEl.style.borderColor = "#f87171";
    setTimeout(() => urlEl.style.borderColor = "", 1500);
    return;
  }

  // Avoid duplicates
  if (state.presets.some((p) => p.url === url)) {
    urlEl.style.borderColor = "#facc15";
    setTimeout(() => urlEl.style.borderColor = "", 1500);
    return;
  }

  state.presets.push({ name, url });
  await saveState(state.presets, state.activeUrl);
  nameEl.value = "";
  urlEl.value = "";
  renderPresets();
}

// ---------------------------------------------------------------------------
// Init
// ---------------------------------------------------------------------------

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

document.getElementById("btn-add").addEventListener("click", addPreset);
document.getElementById("new-url").addEventListener("keydown", (e) => {
  if (e.key === "Enter") addPreset();
});

document.getElementById("btn-connect").addEventListener("click", () => {
  chrome.runtime.sendMessage({ type: "SET_WS_URL", url: state.activeUrl }, (resp) => {
    updateStatusUI(resp?.wsState || "CLOSED");
  });
});

(async () => {
  state = await loadState();
  renderPresets();

  // Query current WS state from background
  chrome.runtime.sendMessage({ type: "GET_STATUS" }, (resp) => {
    updateStatusUI(resp?.wsState || "CLOSED");
  });
})();
