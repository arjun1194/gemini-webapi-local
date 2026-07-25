const MODEL_SYNC_SOURCE = "gemini-webapi-chrome";
const MODEL_SYNC_TARGET = "https://gemini.google.com/app";
const MODEL_HEARTBEAT_MS = 60_000;
const MENU_WAIT_MS = 1_500;

let scheduledDiscovery = null;
let lastCatalogSignature = null;
let expandedPickerOnce = false;
let cachedCompleteModels = [];

function cleanText(value) {
  return typeof value === "string" ? value.trim().replace(/\s+/g, " ") : "";
}

function validUpstreamModelId(value) {
  return typeof value === "string" && /^[0-9a-f]{16}$/.test(value);
}

function menuModels() {
  return Array.from(document.querySelectorAll("gem-menu-item[data-mode-id]"))
    .map((item) => {
      const upstreamModelId = item.getAttribute("data-mode-id");
      const displayName = cleanText(item.querySelector(".label")?.textContent);
      const description = cleanText(item.querySelector(".sublabel")?.textContent);
      if (!validUpstreamModelId(upstreamModelId) || !displayName) {
        return null;
      }
      return { displayName, description, upstreamModelId };
    })
    .filter(Boolean);
}

function selectedModel() {
  const button = document.querySelector(
    '[data-test-id="bard-mode-menu-button"] button[aria-label]'
  );
  if (!button) {
    return null;
  }
  const label = cleanText(button.getAttribute("aria-label"));
  const marker = "currently ";
  const markerIndex = label.toLowerCase().lastIndexOf(marker);
  const displayName = markerIndex >= 0
    ? cleanText(label.slice(markerIndex + marker.length))
    : "";
  const upstreamModelId = cleanText(button.getAttribute("jslog")).match(
    /[0-9a-f]{16}/
  )?.[0];
  if (!displayName || !validUpstreamModelId(upstreamModelId)) {
    return null;
  }
  return { displayName, description: "", upstreamModelId };
}

function catalogPayload() {
  const renderedModels = menuModels();
  if (renderedModels.length > 0) {
    cachedCompleteModels = renderedModels;
  }
  const selected = selectedModel();
  const models = cachedCompleteModels.length > 0
    ? cachedCompleteModels
    : selected
      ? [selected]
      : [];
  if (models.length === 0) {
    return null;
  }
  return {
    version: 1,
    source: MODEL_SYNC_SOURCE,
    targetUrl: MODEL_SYNC_TARGET,
    complete: cachedCompleteModels.length > 0,
    models
  };
}

async function sendCatalog({ force = false } = {}) {
  const payload = catalogPayload();
  if (!payload) {
    return;
  }
  const signature = JSON.stringify(payload);
  if (!force && signature === lastCatalogSignature) {
    return;
  }
  const response = await chrome.runtime.sendMessage({
    type: "models-discovered",
    payload
  });
  if (response?.ok) {
    lastCatalogSignature = signature;
  }
}

function waitForMenuModels() {
  if (menuModels().length > 0) {
    return Promise.resolve();
  }
  return new Promise((resolve) => {
    let finished = false;
    const finish = () => {
      if (finished) {
        return;
      }
      finished = true;
      observer.disconnect();
      clearTimeout(timeout);
      resolve();
    };
    const observer = new MutationObserver(() => {
      if (menuModels().length > 0) {
        finish();
      }
    });
    observer.observe(document.documentElement, { childList: true, subtree: true });
    const timeout = setTimeout(finish, MENU_WAIT_MS);
  });
}

async function expandPickerForCompleteCatalog() {
  if (expandedPickerOnce || document.hidden || menuModels().length > 0) {
    return;
  }
  const button = document.querySelector(
    '[data-test-id="bard-mode-menu-button"] button[aria-label]'
  );
  if (!(button instanceof HTMLButtonElement) || button.disabled) {
    return;
  }
  expandedPickerOnce = true;
  const priorFocus = document.activeElement;
  button.click();
  await waitForMenuModels();
  await sendCatalog();
  if (menuModels().length > 0) {
    button.click();
  }
  if (priorFocus instanceof HTMLElement && priorFocus.isConnected) {
    priorFocus.focus({ preventScroll: true });
  }
}

function scheduleDiscovery() {
  if (scheduledDiscovery !== null) {
    clearTimeout(scheduledDiscovery);
  }
  scheduledDiscovery = setTimeout(() => {
    scheduledDiscovery = null;
    void sendCatalog().catch(() => {});
    void expandPickerForCompleteCatalog().catch(() => {});
  }, 250);
}

const observer = new MutationObserver(scheduleDiscovery);
observer.observe(document.documentElement, {
  childList: true,
  subtree: true,
  attributes: true,
  attributeFilter: ["aria-label", "data-mode-id"]
});

document.addEventListener("visibilitychange", scheduleDiscovery);
window.addEventListener("load", scheduleDiscovery, { once: true });
setInterval(() => {
  void sendCatalog({ force: true }).catch(() => {});
}, MODEL_HEARTBEAT_MS);
scheduleDiscovery();
