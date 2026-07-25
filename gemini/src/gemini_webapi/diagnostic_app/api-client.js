const DEFAULT_TIMEOUT_MS = 90_000;

export class ApiRequestError extends Error {
  constructor(message, { status = 0, code = "", cause } = {}) {
    super(message, { cause });
    this.name = "ApiRequestError";
    this.status = status;
    this.code = code;
  }
}

export class LocalGeminiApi {
  constructor({ apiKey = "", timeoutMs = DEFAULT_TIMEOUT_MS } = {}) {
    this.apiKey = apiKey.trim();
    this.timeoutMs = timeoutMs;
  }

  async json(path, { method = "GET", body, headers = {}, timeoutMs } = {}) {
    const requestHeaders = this.#headers(headers);
    let payload;
    if (body !== undefined) {
      requestHeaders.set("Content-Type", "application/json");
      payload = JSON.stringify(body);
    }
    const response = await this.#fetch(path, {
      method,
      headers: requestHeaders,
      body: payload,
      timeoutMs,
    });
    return this.#readJson(response);
  }

  async uploadDiagnosticFile() {
    const form = new FormData();
    form.append(
      "file",
      new Blob(["Gemini local API diagnostic file.\n"], { type: "text/plain" }),
      "gemini-api-diagnostic.txt",
    );
    form.append("reusable", "true");
    const response = await this.#fetch("/v1/files", {
      method: "POST",
      headers: this.#headers(),
      body: form,
    });
    return this.#readJson(response);
  }

  async stream(path, { body, headers = {}, timeoutMs } = {}) {
    const requestHeaders = this.#headers(headers);
    requestHeaders.set("Content-Type", "application/json");
    const response = await this.#fetch(path, {
      method: "POST",
      headers: requestHeaders,
      body: JSON.stringify(body),
      timeoutMs,
    });
    const contentType = response.headers.get("Content-Type") || "";
    if (!contentType.startsWith("text/event-stream")) {
      throw new ApiRequestError("Expected an SSE response", {
        status: response.status,
      });
    }
    return {
      contentType,
      text: await response.text(),
    };
  }

  #headers(additional = {}) {
    const headers = new Headers(additional);
    headers.set("Accept", "application/json, text/event-stream");
    if (this.apiKey) {
      headers.set("Authorization", `Bearer ${this.apiKey}`);
    }
    return headers;
  }

  async #fetch(path, { timeoutMs = this.timeoutMs, ...options }) {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), timeoutMs);
    try {
      const response = await fetch(path, {
        ...options,
        cache: "no-store",
        credentials: "omit",
        signal: controller.signal,
      });
      if (!response.ok) {
        throw await this.#responseError(response);
      }
      return response;
    } catch (error) {
      if (error instanceof ApiRequestError) {
        throw error;
      }
      if (error instanceof DOMException && error.name === "AbortError") {
        throw new ApiRequestError(`Request timed out after ${Math.round(timeoutMs / 1000)}s`, {
          cause: error,
        });
      }
      throw new ApiRequestError("Could not reach the local Gemini API", { cause: error });
    } finally {
      window.clearTimeout(timer);
    }
  }

  async #readJson(response) {
    const contentType = response.headers.get("Content-Type") || "";
    if (!contentType.startsWith("application/json")) {
      throw new ApiRequestError("Expected a JSON response", {
        status: response.status,
      });
    }
    try {
      return await response.json();
    } catch (error) {
      throw new ApiRequestError("The server returned malformed JSON", {
        status: response.status,
        cause: error,
      });
    }
  }

  async #responseError(response) {
    let message = `HTTP ${response.status}`;
    let code = "";
    try {
      const body = await response.json();
      message = body?.error?.message || message;
      code = body?.error?.code || "";
    } catch {
      // Status remains actionable even when an intermediary returns non-JSON.
    }
    return new ApiRequestError(message, {
      status: response.status,
      code,
    });
  }
}
