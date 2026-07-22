import { SYNC_ENDPOINT, SYNC_TOKEN } from "./config.js";

const TARGET_URL = "https://gemini.google.com/app";
const TARGET_PATTERN = "https://gemini.google.com/*";
const SYNC_SOURCE = "gemini-webapi-chrome";
const STATUS_KEY = "syncStatus";
const FINGERPRINT_KEY = "lastCookieFingerprint";

let queuedCookieHeader = null;
let activeDrain = null;
let lastCookieFingerprint = null;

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
    throw new Error(`Local API rejected cookie sync (HTTP ${response.status}).`);
  }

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

function queueCapturedHeader(cookieHeader) {
  queuedCookieHeader = cookieHeader;
  if (activeDrain) {
    return;
  }
  activeDrain = (async () => {
    while (queuedCookieHeader !== null) {
      const nextHeader = queuedCookieHeader;
      queuedCookieHeader = null;
      try {
        await syncCapturedHeader(nextHeader);
      } catch (error) {
        await recordFailure(error);
      }
    }
  })().finally(() => {
    activeDrain = null;
    if (queuedCookieHeader !== null) {
      queueCapturedHeader(queuedCookieHeader);
    }
  });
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

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message?.type !== "sync-now") {
    return false;
  }
  openGeminiForCapture()
    .then((status) => sendResponse({ ok: true, status }))
    .catch((error) =>
      sendResponse({
        ok: false,
        error: error instanceof Error ? error.message : "Could not open Gemini."
      })
    );
  return true;
});
