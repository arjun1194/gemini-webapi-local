const button = document.querySelector("#sync");
const status = document.querySelector("#status");
const title = document.querySelector("#status-title");
const detail = document.querySelector("#status-detail");

function render(syncStatus) {
  status.classList.toggle("error", syncStatus?.ok === false);
  status.classList.toggle("success", syncStatus?.ok === true);
  if (!syncStatus) {
    title.textContent = "Not synced yet";
    detail.textContent = "Start the local API, then open or refresh Gemini.";
    return;
  }
  if (syncStatus.state === "waiting") {
    title.textContent = "Waiting for Gemini";
    detail.textContent = "The session will sync when Gemini sends its next request.";
    return;
  }
  if (syncStatus.ok) {
    title.textContent = "Session synced";
    const when = new Date(syncStatus.at).toLocaleString();
    detail.textContent = `${syncStatus.cookieCount} cookies sent securely at ${when}.`;
    return;
  }
  title.textContent = "Sync needs attention";
  detail.textContent = syncStatus.error || "Open Gemini and make sure the local API is running.";
}

async function loadStatus() {
  const { syncStatus } = await chrome.storage.local.get("syncStatus");
  render(syncStatus);
}

button.addEventListener("click", async () => {
  button.disabled = true;
    button.textContent = "Opening Gemini…";
  try {
    const response = await chrome.runtime.sendMessage({ type: "sync-now" });
    if (!response?.ok) {
      throw new Error(response?.error || "Cookie sync failed.");
    }
    render(response.status);
  } catch (error) {
    render({
      ok: false,
      at: new Date().toISOString(),
      error: error instanceof Error ? error.message : "Cookie sync failed."
    });
  } finally {
    button.disabled = false;
    button.textContent = "Open or refresh Gemini";
  }
});

void loadStatus();
