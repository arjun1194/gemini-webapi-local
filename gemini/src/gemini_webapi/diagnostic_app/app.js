import { LocalGeminiApi } from "./api-client.js";
import { OPERATION_GROUPS, OPERATIONS } from "./config.js";
import { DiagnosticSuite } from "./diagnostic-suite.js";

const elements = {
  apiKey: document.querySelector("#api-key"),
  checkServer: document.querySelector("#check-server"),
  failedCount: document.querySelector("#failed-count"),
  includeResearch: document.querySelector("#include-research"),
  lastRun: document.querySelector("#last-run"),
  model: document.querySelector("#model"),
  operationGroups: document.querySelector("#operation-groups"),
  otherCount: document.querySelector("#other-count"),
  passedCount: document.querySelector("#passed-count"),
  runNote: document.querySelector("#run-note"),
  runSuite: document.querySelector("#run-suite"),
  serverOrigin: document.querySelector("#server-origin"),
  serverState: document.querySelector("#server-state"),
  serverStateDetail: document.querySelector("#server-state-detail"),
  serverStateTitle: document.querySelector("#server-state-title"),
  summaryDetail: document.querySelector("#summary-detail"),
  summaryTitle: document.querySelector("#summary-title"),
};

const results = new Map();
let running = false;

renderOperations();
elements.serverOrigin.textContent = window.location.origin;
elements.checkServer.addEventListener("click", () => runDiagnostics({ full: false }));
elements.runSuite.addEventListener("click", () => runDiagnostics({ full: true }));
elements.apiKey.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !running) {
    runDiagnostics({ full: false });
  }
});

runDiagnostics({ full: false, automatic: true });

async function runDiagnostics({ full, automatic = false }) {
  if (running) {
    return;
  }
  running = true;
  setControlsDisabled(true);
  if (full) {
    resetResults();
    elements.summaryTitle.textContent = "Diagnostic suite running";
    elements.summaryDetail.textContent =
      "Requests run sequentially to respect the local upstream concurrency limit.";
  }

  const client = new LocalGeminiApi({ apiKey: elements.apiKey.value });
  const suite = new DiagnosticSuite({
    client,
    selectedModel: elements.model.value,
    includeResearch: elements.includeResearch.checked,
    onModels: populateModels,
    onResult: updateResult,
  });

  const probe = full ? await suite.runAll() : await suite.probe();
  updateServerState(probe);
  updateSummary({ full, automatic });
  elements.lastRun.textContent = `Last checked ${new Intl.DateTimeFormat([], {
    hour: "numeric",
    minute: "2-digit",
    second: "2-digit",
  }).format(new Date())}`;
  running = false;
  setControlsDisabled(false);
}

function renderOperations() {
  for (const group of OPERATION_GROUPS) {
    const section = document.createElement("section");
    section.className = "operation-group";
    section.setAttribute("aria-labelledby", `group-${group.id}`);

    const heading = document.createElement("div");
    heading.className = "group-heading";
    const title = document.createElement("h3");
    title.id = `group-${group.id}`;
    title.textContent = group.label;
    const description = document.createElement("p");
    description.textContent = group.description;
    heading.append(title, description);

    const list = document.createElement("div");
    list.className = "operation-list";
    for (const operation of OPERATIONS.filter((item) => item.group === group.id)) {
      list.append(renderOperation(operation));
    }
    section.append(heading, list);
    elements.operationGroups.append(section);
  }
}

function renderOperation(operation) {
  const article = document.createElement("article");
  article.className = "operation";
  article.dataset.operation = operation.id;
  article.dataset.status = "waiting";

  const status = document.createElement("span");
  status.className = "operation-status";
  status.textContent = "Waiting";

  const identity = document.createElement("div");
  identity.className = "operation-identity";
  const label = document.createElement("strong");
  label.textContent = operation.label;
  const route = document.createElement("code");
  route.textContent = `${operation.method} ${operation.path}`;
  identity.append(label, route);

  const detail = document.createElement("p");
  detail.className = "operation-detail";
  detail.textContent = "Not run";

  const duration = document.createElement("span");
  duration.className = "operation-duration";
  duration.textContent = "—";

  article.append(status, identity, detail, duration);
  return article;
}

function updateResult(operationId, result) {
  results.set(operationId, result);
  const article = document.querySelector(`[data-operation="${operationId}"]`);
  if (!article) {
    return;
  }
  article.dataset.status = result.status;
  article.querySelector(".operation-status").textContent = statusLabel(result.status);
  article.querySelector(".operation-detail").textContent = result.detail;
  article.querySelector(".operation-duration").textContent = formatDuration(result.durationMs);
  updateCounts();
}

function resetResults() {
  results.clear();
  for (const article of document.querySelectorAll(".operation")) {
    article.dataset.status = "waiting";
    article.querySelector(".operation-status").textContent = "Waiting";
    article.querySelector(".operation-detail").textContent = "Not run";
    article.querySelector(".operation-duration").textContent = "—";
  }
  updateCounts();
}

function populateModels(models) {
  const previous = elements.model.value;
  elements.model.replaceChildren();
  for (const model of models) {
    const option = document.createElement("option");
    option.value = model.id;
    option.textContent = model.id;
    elements.model.append(option);
  }
  if (models.some((model) => model.id === previous)) {
    elements.model.value = previous;
  }
  elements.model.disabled = models.length === 0 || running;
}

function updateServerState(probe) {
  if (!probe.online) {
    elements.serverState.dataset.state = "offline";
    elements.serverStateTitle.textContent = "Server unavailable";
    elements.serverStateDetail.textContent = "Start gemini-webapi and reload this page";
    return;
  }
  if (!probe.authenticated) {
    elements.serverState.dataset.state = "warning";
    elements.serverStateTitle.textContent = probe.authenticationRequired
      ? "API key required"
      : "Server needs attention";
    elements.serverStateDetail.textContent = probe.authenticationRequired
      ? "Enter the local key to test protected routes"
      : "Health passed, but model discovery failed";
    return;
  }
  elements.serverState.dataset.state = "online";
  elements.serverStateTitle.textContent = "Server functional";
  elements.serverStateDetail.textContent = "Health and model discovery passed";
}

function updateSummary({ full, automatic }) {
  const values = [...results.values()];
  const failures = values.filter((result) => result.status === "failed");
  const passed = values.filter((result) => result.status === "passed");
  const skipped = values.filter((result) => result.status === "skipped");

  if (full) {
    if (failures.length > 0) {
      elements.summaryTitle.textContent = `${failures.length} check${failures.length === 1 ? "" : "s"} failed`;
      elements.summaryDetail.textContent =
        "Review the failed rows below. Successful cleanup calls are shown separately.";
    } else if (skipped.length > 0) {
      elements.summaryTitle.textContent = `${passed.length} checks passed`;
      elements.summaryDetail.textContent =
        "No failures. Skipped checks were not verified in this run.";
    } else {
      elements.summaryTitle.textContent = "All public API checks passed";
      elements.summaryDetail.textContent =
        "Every public route completed successfully in this run.";
    }
  } else if (failures.length > 0) {
    elements.summaryTitle.textContent = "Server probe needs attention";
    elements.summaryDetail.textContent = automatic
      ? "Enter the local API key if protected routes require it."
      : "Review the server and discovery rows below.";
  } else {
    elements.summaryTitle.textContent = "Server probe passed";
    elements.summaryDetail.textContent =
      "Run the public API suite when you want end-to-end generation checks.";
  }
}

function updateCounts() {
  const values = [...results.values()];
  const passed = values.filter((result) => result.status === "passed").length;
  const failed = values.filter((result) => result.status === "failed").length;
  elements.passedCount.textContent = String(passed);
  elements.failedCount.textContent = String(failed);
  elements.otherCount.textContent = String(OPERATIONS.length - passed - failed);
}

function setControlsDisabled(disabled) {
  elements.apiKey.disabled = disabled;
  elements.checkServer.disabled = disabled;
  elements.includeResearch.disabled = disabled;
  elements.runSuite.disabled = disabled;
  elements.model.disabled = disabled || elements.model.options.length <= 1;
  elements.runNote.textContent = disabled
    ? "Diagnostic requests are running. Keep this page open."
    : "Generation calls are sent once and are never automatically retried.";
}

function statusLabel(status) {
  return {
    failed: "Failed",
    passed: "Passed",
    running: "Running",
    skipped: "Skipped",
  }[status] || "Waiting";
}

function formatDuration(durationMs) {
  if (!durationMs) {
    return "—";
  }
  if (durationMs < 1000) {
    return `${Math.round(durationMs)} ms`;
  }
  return `${(durationMs / 1000).toFixed(durationMs < 10_000 ? 1 : 0)} s`;
}
