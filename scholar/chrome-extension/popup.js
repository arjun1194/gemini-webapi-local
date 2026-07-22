"use strict";

const { baseUrl, token } = globalThis.SCHOLAR_BRIDGE_CONFIG;
const status = document.getElementById("status");

fetch(`${baseUrl}/v1/status`, {
  headers: { "X-Scholar-Bridge-Token": token }
}).then((response) => {
  status.textContent = response.status === 401 || response.status === 403
    ? "Bridge authentication failed"
    : "Local MCP bridge is reachable";
}).catch(() => {
  status.textContent = "Local MCP is not currently running";
});
