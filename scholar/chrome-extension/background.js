"use strict";

importScripts("bridge_config.js");

const { baseUrl, token } = globalThis.SCHOLAR_BRIDGE_CONFIG;
const ACTIVE_KEY = "scholarActiveJob";
const TAB_KEY = "scholarDedicatedTabId";
let polling = false;
let handledJobId = null;

const bridgeHeaders = Object.freeze({
  "X-Scholar-Bridge-Token": token
});

async function pollForever() {
  if (polling) return;
  polling = true;
  try {
    while (true) {
      const active = (await chrome.storage.session.get(ACTIVE_KEY))[ACTIVE_KEY];
      if (active) {
        if (Date.now() - (active.claimed_at || 0) > 70000) {
          await chrome.storage.session.remove(ACTIVE_KEY);
          handledJobId = null;
          continue;
        }
        if (handledJobId !== active.id) {
          handledJobId = active.id;
          await resumeJob(active);
        }
        await delay(750);
        continue;
      }
      try {
        const response = await fetch(`${baseUrl}/v1/jobs/next`, {
          method: "GET",
          headers: bridgeHeaders,
          cache: "no-store"
        });
        if (response.status === 204) continue;
        if (!response.ok) {
          await delay(2000);
          continue;
        }
        const job = await response.json();
        if (!validJob(job)) {
          await delay(2000);
          continue;
        }
        const activeJob = { ...job, claimed_at: Date.now() };
        handledJobId = job.id;
        await chrome.storage.session.set({ [ACTIVE_KEY]: activeJob });
        await runJob(activeJob);
      } catch (_error) {
        await delay(2000);
      }
    }
  } finally {
    polling = false;
  }
}

async function runJob(job) {
  if (job.operation === "citation_export") {
    await fetchCitationExport(job);
    return;
  }
  const { tab, created } = await dedicatedTab(job.url);
  if (created) return;
  const current = typeof tab.url === "string" ? tab.url : "";
  if (sameScholarUrl(current, job.url)) {
    try {
      await chrome.tabs.sendMessage(tab.id, { type: "scholar.extract" });
      return;
    } catch (_error) {
      await chrome.tabs.reload(tab.id);
      return;
    }
  }
  await chrome.tabs.update(tab.id, { url: job.url, active: false });
}

async function resumeJob(job) {
  if (!validJob(job)) {
    await chrome.storage.session.remove(ACTIVE_KEY);
    return;
  }
  if (job.operation === "citation_export") return;
  const stored = await chrome.storage.local.get(TAB_KEY);
  const tabId = stored[TAB_KEY];
  if (!Number.isInteger(tabId)) {
    await runJob(job);
    return;
  }
  try {
    await chrome.tabs.sendMessage(tabId, { type: "scholar.extract" });
  } catch (_error) {
    await runJob(job);
  }
}

async function dedicatedTab(initialUrl) {
  const stored = await chrome.storage.local.get(TAB_KEY);
  const tabId = stored[TAB_KEY];
  if (Number.isInteger(tabId)) {
    try {
      return { tab: await chrome.tabs.get(tabId), created: false };
    } catch (_error) {
      await chrome.storage.local.remove(TAB_KEY);
    }
  }
  const tab = await chrome.tabs.create({
    url: initialUrl,
    active: false
  });
  await chrome.storage.local.set({ [TAB_KEY]: tab.id });
  return { tab, created: true };
}

async function fetchCitationExport(job) {
  try {
    const response = await fetch(job.url, {
      method: "GET",
      credentials: "include",
      cache: "no-store"
    });
    const content = await response.text();
    if (!response.ok || content.length > 512000) {
      await postResult(job, { status: "error" });
      return;
    }
    await postResult(job, {
      status: "completed",
      payload: { kind: "citation_export", content }
    });
  } catch (_error) {
    await postResult(job, { status: "error" });
  }
}

async function postResult(job, result, tabId = null) {
  if (result.status === "human_verification_required" && Number.isInteger(tabId)) {
    try {
      const tab = await chrome.tabs.update(tabId, { active: true });
      if (Number.isInteger(tab.windowId)) {
        await chrome.windows.update(tab.windowId, { focused: true });
      }
    } catch (_error) {
      // The MCP still receives the typed challenge if the window cannot be focused.
    }
  }
  try {
    const response = await fetch(`${baseUrl}/v1/jobs/${job.id}/result`, {
      method: "POST",
      headers: {
        ...bridgeHeaders,
        "Content-Type": "application/json"
      },
      body: JSON.stringify(result),
      cache: "no-store"
    });
    if (response.ok || response.status === 404) {
      await chrome.storage.session.remove(ACTIVE_KEY);
      handledJobId = null;
    }
  } catch (_error) {
    // Keep the active job so the service worker can retry while the MCP is alive.
  }
}

chrome.runtime.onMessage.addListener((message, sender) => {
  if (message?.type !== "scholar.page" || !Number.isInteger(sender.tab?.id)) {
    return;
  }
  void (async () => {
    const active = (await chrome.storage.session.get(ACTIVE_KEY))[ACTIVE_KEY];
    if (!active || !validJob(active)) return;
    const stored = await chrome.storage.local.get(TAB_KEY);
    if (stored[TAB_KEY] !== sender.tab.id) return;
    await postResult(active, message.result, sender.tab.id);
  })();
});

chrome.runtime.onInstalled.addListener(() => { void pollForever(); });
chrome.runtime.onStartup.addListener(() => { void pollForever(); });
void pollForever();

function validJob(job) {
  if (!job || job.version !== 1) return false;
  if (!/^[A-Za-z0-9_-]{16,64}$/.test(job.id)) return false;
  if (![
    "search_page",
    "author_search_page",
    "author_profile",
    "profile_article",
    "citation_bundle",
    "citation_export"
  ].includes(job.operation)) return false;
  try {
    const url = new URL(job.url);
    if (url.protocol !== "https:") return false;
    if (job.operation === "citation_export") {
      return url.hostname === "scholar.googleusercontent.com" && /^\/scholar\.(?:bib|enw|ris|rfw)$/.test(url.pathname);
    }
    return url.hostname === "scholar.google.com" && ["/scholar", "/citations"].includes(url.pathname);
  } catch (_error) {
    return false;
  }
}

function sameScholarUrl(left, right) {
  try {
    return new URL(left).href === new URL(right).href;
  } catch (_error) {
    return false;
  }
}

function delay(milliseconds) {
  return new Promise((resolve) => setTimeout(resolve, milliseconds));
}
