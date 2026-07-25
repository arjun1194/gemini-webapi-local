import { SYNC_ENDPOINT, SYNC_TOKEN } from "./config.js";

const TARGET_URL = "https://gemini.google.com/app";
const TARGET_PATTERN = "https://gemini.google.com/*";
const SYNC_SOURCE = "gemini-webapi-chrome";
const MODEL_SYNC_ENDPOINT = SYNC_ENDPOINT.replace(/\/cookies$/, "/models");
const STATUS_KEY = "syncStatus";
const FINGERPRINT_KEY = "lastCookieFingerprint";
const SYNC_DEBOUNCE_MS = 750;
const SYNC_MAX_WAIT_MS = 5000;

let queuedCookieHeader = null;
let activeDrain = null;
let drainTimer = null;
let firstQueuedAt = null;
let lastCookieFingerprint = null;
let pairingBlocked = false;

class LocalSyncError extends Error {
  constructor(message, status) {
    super(message);
    this.name = "LocalSyncError";
    this.status = status;
  }
}

function rejectIfPairingBlocked() {
  if (pairingBlocked) {
    throw new LocalSyncError(
      "Local API pairing was rejected. Correct the server pairing, then choose Open or refresh Gemini to retry once.",
      401
    );
  }
}

function rejectResponse(operation, response) {
  if (response.status === 401 || response.status === 403) {
    pairingBlocked = true;
    queuedCookieHeader = null;
    firstQueuedAt = null;
    if (drainTimer !== null) {
      clearTimeout(drainTimer);
      drainTimer = null;
    }
  }
  const pairingHelp =
    response.status === 401 || response.status === 403
      ? " The running server and this extension are not using the same pairing. Restart the paired server, or reload the extension from that server's matching chrome-extension folder."
      : "";
  throw new LocalSyncError(
    `Local API rejected ${operation} (HTTP ${response.status}).${pairingHelp}`,
    response.status
  );
}

function cookieRecords(cookieHeader) {
  return cookieHeader
    .split(";")
    .map((item) => item.trim())
    .filter(Boolean)
    .map((item) => {
      const separator = item.indexOf("=");
      if (separator <= 0) {
        return null;
      }
      return {
        name: item.slice(0, separator),
        value: item.slice(separator + 1)
      };
    })
    .filter(Boolean);
}

async function fingerprint(value) {
  const bytes = new TextEncoder().encode(value);
  const digest = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(digest), (byte) =>
    byte.toString(16).padStart(2, "0")
  ).join("");
}

async function syncCapturedHeader(cookieHeader) {
  rejectIfPairingBlocked();
  const cookies = cookieRecords(cookieHeader);
  if (cookies.length === 0) {
    return;
  }

  const currentFingerprint = await fingerprint(cookieHeader);
  if (lastCookieFingerprint === null) {
    const stored = await chrome.storage.local.get(FINGERPRINT_KEY);
    lastCookieFingerprint = stored[FINGERPRINT_KEY] || null;
  }
  if (currentFingerprint === lastCookieFingerprint) {
    return;
  }

  const response = await fetch(SYNC_ENDPOINT, {
    method: "POST",
    credentials: "omit",
    cache: "no-store",
    headers: {
      "Authorization": `Bearer ${SYNC_TOKEN}`,
      "Content-Type": "application/json",
      "X-Gemini-Cookie-Sync": "1"
    },
    body: JSON.stringify({
      version: 1,
      source: SYNC_SOURCE,
      targetUrl: TARGET_URL,
      cookies
    })
  });
  if (!response.ok) {
    rejectResponse("cookie sync", response);
  }

  pairingBlocked = false;
  lastCookieFingerprint = currentFingerprint;
  const status = {
    ok: true,
    state: "synced",
    at: new Date().toISOString(),
    cookieCount: cookies.length,
    error: null
  };
  await chrome.storage.local.set({
    [STATUS_KEY]: status,
    [FINGERPRINT_KEY]: currentFingerprint
  });
  await setBadge("success");
}

async function syncDiscoveredModels(payload, sender) {
  rejectIfPairingBlocked();
  if (
    !sender?.tab?.url?.startsWith(TARGET_PATTERN.slice(0, -1)) ||
    payload?.source !== SYNC_SOURCE ||
    payload?.targetUrl !== TARGET_URL
  ) {
    throw new Error("Model discovery must originate from Gemini Web.");
  }
  const response = await fetch(MODEL_SYNC_ENDPOINT, {
    method: "POST",
    credentials: "omit",
    cache: "no-store",
    headers: {
      "Authorization": `Bearer ${SYNC_TOKEN}`,
      "Content-Type": "application/json",
      "X-Gemini-Cookie-Sync": "1"
    },
    body: JSON.stringify(payload)
  });
  if (!response.ok) {
    rejectResponse("model sync", response);
  }
  pairingBlocked = false;
  return response.json();
}

async function recordFailure(error) {
  const message = error instanceof Error ? error.message : "Cookie sync failed.";
  const status = {
    ok: false,
    state: "error",
    at: new Date().toISOString(),
    cookieCount: null,
    error: message
  };
  await chrome.storage.local.set({ [STATUS_KEY]: status });
  await setBadge("error");
}

function scheduleDrain() {
  if (pairingBlocked || activeDrain || queuedCookieHeader === null) {
    return;
  }
  const now = Date.now();
  if (firstQueuedAt === null) {
    firstQueuedAt = now;
  }
  const maxWaitRemaining = Math.max(0, SYNC_MAX_WAIT_MS - (now - firstQueuedAt));
  const delay = Math.min(SYNC_DEBOUNCE_MS, maxWaitRemaining);
  if (drainTimer !== null) {
    clearTimeout(drainTimer);
  }
  drainTimer = setTimeout(() => {
    drainTimer = null;
    void drainCapturedHeader();
  }, delay);
}

function queueCapturedHeader(cookieHeader) {
  if (pairingBlocked) {
    return;
  }
  queuedCookieHeader = cookieHeader;
  scheduleDrain();
}

async function drainCapturedHeader() {
  if (pairingBlocked || activeDrain || queuedCookieHeader === null) {
    return;
  }
  const nextHeader = queuedCookieHeader;
  queuedCookieHeader = null;
  firstQueuedAt = null;
  activeDrain = (async () => {
    try {
      await syncCapturedHeader(nextHeader);
    } catch (error) {
      await recordFailure(error);
    }
  })().finally(() => {
    activeDrain = null;
    if (queuedCookieHeader !== null) {
      scheduleDrain();
    }
  });
  await activeDrain;
}

async function setBadge(state) {
  const badges = {
    success: { color: "#188038", text: "OK" },
    error: { color: "#b3261e", text: "!" },
    waiting: { color: "#1a73e8", text: "…" }
  };
  const badge = badges[state];
  await chrome.action.setBadgeBackgroundColor({ color: badge.color });
  await chrome.action.setBadgeText({ text: badge.text });
}

async function openGeminiForCapture() {
  pairingBlocked = false;
  queuedCookieHeader = null;
  firstQueuedAt = null;
  if (drainTimer !== null) {
    clearTimeout(drainTimer);
    drainTimer = null;
  }
  const status = {
    ok: null,
    state: "waiting",
    at: new Date().toISOString(),
    cookieCount: null,
    error: null
  };
  await chrome.storage.local.set({ [STATUS_KEY]: status });
  await chrome.storage.local.remove(FINGERPRINT_KEY);
  lastCookieFingerprint = null;
  await setBadge("waiting");

  const matchingTabs = await chrome.tabs.query({ url: TARGET_PATTERN });
  const existingTab = matchingTabs.find((tab) => typeof tab.id === "number");
  if (existingTab) {
    await chrome.tabs.update(existingTab.id, { active: true });
    await chrome.tabs.reload(existingTab.id);
  } else {
    await chrome.tabs.create({ url: TARGET_URL, active: true });
  }
  return status;
}

chrome.webRequest.onBeforeSendHeaders.addListener(
  (details) => {
    const cookieHeader = details.requestHeaders?.find(
      (header) => header.name.toLowerCase() === "cookie"
    );
    if (typeof cookieHeader?.value === "string" && cookieHeader.value) {
      queueCapturedHeader(cookieHeader.value);
    }
  },
  { urls: [TARGET_PATTERN] },
  ["requestHeaders", "extraHeaders"]
);

chrome.runtime.onInstalled.addListener(() => {
  void chrome.storage.local.set({
    [STATUS_KEY]: {
      ok: null,
      state: "waiting",
      at: new Date().toISOString(),
      cookieCount: null,
      error: null
    }
  });
  void setBadge("waiting");
});

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  let operation;
  if (message?.type === "sync-now") {
    operation = openGeminiForCapture().then((status) => ({ ok: true, status }));
  } else if (message?.type === "models-discovered") {
    operation = syncDiscoveredModels(message.payload, sender).then((result) => ({
      ok: true,
      result
    }));
  } else {
    return false;
  }
  operation
    .then(sendResponse)
    .catch((error) =>
      sendResponse({
        ok: false,
        error: error instanceof Error ? error.message : "Local sync failed."
      })
    );
  return true;
});
