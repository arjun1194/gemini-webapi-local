import { DIAGNOSTIC_PROMPT, OPERATIONS, RESEARCH_PROMPT } from "./config.js";

const RESEARCH_TIMEOUT_MS = 8 * 60 * 1000;
const RESEARCH_POLL_MS = 5_000;

export class DiagnosticSuite {
  constructor({
    client,
    selectedModel = "",
    includeResearch = false,
    onResult = () => {},
    onModels = () => {},
  }) {
    this.client = client;
    this.selectedModel = selectedModel;
    this.includeResearch = includeResearch;
    this.onResult = onResult;
    this.onModels = onModels;
    this.models = [];
  }

  async probe() {
    const health = await this.#check("health", async () => {
      const body = await this.client.json("/health");
      requireValue(body?.status === "ok", "Health status was not ok");
      requireValue(body?.service === "gemini-webapi-local", "Unexpected service name");
      return body.cookie_sync_configured
        ? "Server online · Chrome sync configured"
        : "Server online · Chrome sync not configured";
    });

    const models = await this.#check("listModels", async () => {
      const body = await this.client.json("/v1/models");
      requireValue(Array.isArray(body?.data) && body.data.length > 0, "No models returned");
      this.models = body.data;
      this.onModels(this.models);
      return `${body.data.length} model${body.data.length === 1 ? "" : "s"} available`;
    });

    await this.#check("listGeminiModels", async () => {
      const body = await this.client.json("/v1beta/models");
      requireValue(
        Array.isArray(body?.models) && body.models.length > 0,
        "No Gemini-shaped models returned",
      );
      return `${body.models.length} Gemini-shaped model${body.models.length === 1 ? "" : "s"}`;
    });

    return {
      online: health.ok,
      authenticated: models.ok,
      authenticationRequired:
        !models.ok && models.error?.status === 401,
    };
  }

  async runAll() {
    const probe = await this.probe();
    if (!probe.authenticated || this.models.length === 0) {
      this.#skipRemaining(
        "Model discovery must pass before mutating or generation checks run",
      );
      return probe;
    }

    const model = this.#resolveModel();
    await this.#runFileLifecycle();
    await this.#runConversationLifecycle(model);
    await this.#runGenerationChecks(model);
    await this.#runResearchChecks();
    return probe;
  }

  #resolveModel() {
    if (this.selectedModel && this.models.some((model) => model.id === this.selectedModel)) {
      return this.selectedModel;
    }
    return this.models[0].id;
  }

  async #runFileLifecycle() {
    let fileId = "";
    const upload = await this.#check("uploadFile", async () => {
      const body = await this.client.uploadDiagnosticFile();
      requireString(body?.id, "Upload did not return a file ID");
      requireValue(body.status === "ready", `Unexpected file status: ${body.status}`);
      fileId = body.id;
      return `${body.filename} · ${body.size} bytes`;
    });
    if (!upload.ok) {
      this.#skip("getFile", "Upload failed");
      this.#skip("deleteFile", "No file was created");
      return;
    }

    await this.#check("getFile", async () => {
      const body = await this.client.json(`/v1/files/${encodeURIComponent(fileId)}`);
      requireValue(body?.id === fileId, "Returned the wrong file resource");
      return `Ready · ${body.mime_type}`;
    });

    await this.#check("deleteFile", async () => {
      const body = await this.client.json(`/v1/files/${encodeURIComponent(fileId)}`, {
        method: "DELETE",
      });
      requireValue(body?.id === fileId && body.deleted === true, "File was not deleted");
      fileId = "";
      return "Diagnostic file removed";
    });
  }

  async #runConversationLifecycle(model) {
    let conversationId = "";
    const created = await this.#check("createConversation", async () => {
      const body = await this.client.json("/v1/conversations", {
        method: "POST",
        body: {
          model,
          extended_thinking: false,
          system_instruction: "Answer diagnostic prompts briefly.",
          attachment_ids: [],
        },
      });
      requireString(body?.id, "Conversation did not return an ID");
      conversationId = body.id;
      return `${body.id.slice(0, 17)}… · ${body.model}`;
    });
    if (!created.ok) {
      for (const operation of [
        "getConversation",
        "updateConversation",
        "sendMessage",
        "streamMessage",
        "deleteConversation",
      ]) {
        this.#skip(operation, "Conversation creation failed");
      }
      return;
    }

    await this.#check("getConversation", async () => {
      const body = await this.client.json(
        `/v1/conversations/${encodeURIComponent(conversationId)}`,
      );
      requireValue(body?.id === conversationId, "Returned the wrong conversation");
      return `${body.status} · ${body.turn_count} turns`;
    });

    await this.#check("updateConversation", async () => {
      const body = await this.client.json(
        `/v1/conversations/${encodeURIComponent(conversationId)}`,
        {
          method: "PATCH",
          body: { model, extended_thinking: false },
        },
      );
      requireValue(body?.id === conversationId && body.model === model, "Update was not applied");
      return `Model confirmed as ${body.model}`;
    });

    await this.#check("sendMessage", async () => {
      const body = await this.client.json(
        `/v1/conversations/${encodeURIComponent(conversationId)}/messages`,
        {
          method: "POST",
          body: { content: DIAGNOSTIC_PROMPT, stream: false },
        },
      );
      requireString(
        body?.choices?.[0]?.message?.content,
        "Conversation response contained no text",
      );
      return `Turn ${body.conversation?.turn_count ?? "completed"}`;
    });

    await this.#check("streamMessage", async () => {
      const response = await this.client.stream(
        `/v1/conversations/${encodeURIComponent(conversationId)}/messages`,
        {
          body: { content: DIAGNOSTIC_PROMPT, stream: true },
        },
      );
      requireOpenAIStream(response.text);
      return `${countSseEvents(response.text)} SSE events`;
    });

    await this.#check("deleteConversation", async () => {
      const body = await this.client.json(
        `/v1/conversations/${encodeURIComponent(conversationId)}`,
        { method: "DELETE" },
      );
      requireValue(
        body?.id === conversationId && body.deleted === true,
        "Conversation was not deleted",
      );
      conversationId = "";
      return "Diagnostic conversation removed";
    });
  }

  async #runGenerationChecks(model) {
    await this.#check("createChatCompletion", async () => {
      const body = await this.client.json("/v1/chat/completions", {
        method: "POST",
        body: {
          model,
          messages: [{ role: "user", content: DIAGNOSTIC_PROMPT }],
          stream: false,
        },
      });
      requireString(body?.choices?.[0]?.message?.content, "Chat completion contained no text");
      return `${body.model} returned text`;
    });

    await this.#check("streamChatCompletion", async () => {
      const response = await this.client.stream("/v1/chat/completions", {
        body: {
          model,
          messages: [{ role: "user", content: DIAGNOSTIC_PROMPT }],
          stream: true,
        },
      });
      requireOpenAIStream(response.text);
      return `${countSseEvents(response.text)} SSE events`;
    });

    const encodedModel = encodeURIComponent(model);
    await this.#check("generateContent", async () => {
      const body = await this.client.json(
        `/v1beta/models/${encodedModel}:generateContent`,
        {
          method: "POST",
          body: {
            contents: [{ role: "user", parts: [{ text: DIAGNOSTIC_PROMPT }] }],
          },
        },
      );
      requireString(
        body?.candidates?.[0]?.content?.parts?.[0]?.text,
        "GenerateContent contained no text",
      );
      return `${body.modelVersion} returned a candidate`;
    });

    await this.#check("streamGenerateContent", async () => {
      const response = await this.client.stream(
        `/v1beta/models/${encodedModel}:streamGenerateContent`,
        {
          body: {
            contents: [{ role: "user", parts: [{ text: DIAGNOSTIC_PROMPT }] }],
          },
        },
      );
      requireValue(
        response.text.includes('"candidates"') && countSseEvents(response.text) > 0,
        "Native stream contained no candidate events",
      );
      return `${countSseEvents(response.text)} SSE events`;
    });
  }

  async #runResearchChecks() {
    if (!this.includeResearch) {
      for (const operation of ["createResearch", "getResearch", "getResearchResponse"]) {
        this.#skip(operation, "Opt in to Deep Research to run this check");
      }
      return;
    }

    const researchModel = this.models.find(
      (model) => model.capabilities?.deep_research === true,
    )?.id;
    if (!researchModel) {
      for (const operation of ["createResearch", "getResearch", "getResearchResponse"]) {
        this.#skip(operation, "No discovered model advertises Deep Research");
      }
      return;
    }

    let researchId = "";
    const idempotencyKey = `diagnostic-${crypto.randomUUID()}`;
    const created = await this.#check("createResearch", async () => {
      const body = await this.client.json("/v1/research", {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: {
          prompt: RESEARCH_PROMPT,
          model: researchModel,
          extended_thinking: true,
          sources: ["google_search"],
        },
        timeoutMs: 120_000,
      });
      requireString(body?.id, "Research registration did not return an ID");
      researchId = body.id;
      return `${body.status} · ${body.id.slice(0, 17)}…`;
    });
    if (!created.ok) {
      this.#skip("getResearch", "Research registration failed");
      this.#skip("getResearchResponse", "No research resource was created");
      return;
    }

    const completed = await this.#pollResearch(researchId);
    if (!completed) {
      this.#skip("getResearchResponse", "Research did not complete successfully");
      return;
    }

    await this.#check("getResearchResponse", async () => {
      const body = await this.client.json(
        `/v1/research/${encodeURIComponent(researchId)}/response`,
      );
      requireString(body?.response?.text, "Completed research contained no report");
      return "Completed report is available";
    });
  }

  async #pollResearch(researchId) {
    const started = performance.now();
    this.onResult("getResearch", {
      status: "running",
      detail: "Waiting for the research worker",
      durationMs: 0,
    });
    try {
      while (performance.now() - started < RESEARCH_TIMEOUT_MS) {
        const body = await this.client.json(
          `/v1/research/${encodeURIComponent(researchId)}`,
        );
        requireString(body?.status, "Research status was missing");
        const durationMs = performance.now() - started;
        if (body.status === "completed") {
          this.onResult("getResearch", {
            status: "passed",
            detail: "Research completed",
            durationMs,
          });
          return true;
        }
        if (["failed", "state_uncertain"].includes(body.status)) {
          throw new Error(`Research ended in ${body.status}`);
        }
        this.onResult("getResearch", {
          status: "running",
          detail: `Current status: ${body.status}`,
          durationMs,
        });
        await wait(RESEARCH_POLL_MS);
      }
      throw new Error("Research did not finish within 8 minutes");
    } catch (error) {
      this.onResult("getResearch", {
        status: "failed",
        detail: errorMessage(error),
        durationMs: performance.now() - started,
      });
      return false;
    }
  }

  async #check(operation, action) {
    const started = performance.now();
    this.onResult(operation, {
      status: "running",
      detail: "Request in progress",
      durationMs: 0,
    });
    try {
      const detail = await action();
      const result = {
        ok: true,
        value: detail,
        status: "passed",
        detail,
        durationMs: performance.now() - started,
      };
      this.onResult(operation, result);
      return result;
    } catch (error) {
      const result = {
        ok: false,
        error,
        status: "failed",
        detail: errorMessage(error),
        durationMs: performance.now() - started,
      };
      this.onResult(operation, result);
      return result;
    }
  }

  #skipRemaining(detail) {
    for (const operation of OPERATIONS) {
      if (!["health", "listModels", "listGeminiModels"].includes(operation.id)) {
        this.#skip(operation.id, detail);
      }
    }
  }

  #skip(operation, detail) {
    this.onResult(operation, {
      status: "skipped",
      detail,
      durationMs: 0,
    });
  }
}

function requireValue(condition, message) {
  if (!condition) {
    throw new Error(message);
  }
}

function requireString(value, message) {
  requireValue(typeof value === "string" && value.trim().length > 0, message);
}

function requireOpenAIStream(text) {
  requireValue(text.includes("data: "), "Stream contained no SSE data");
  requireValue(text.trimEnd().endsWith("data: [DONE]"), "Stream did not finish with [DONE]");
}

function countSseEvents(text) {
  return text.split(/\r?\n/).filter((line) => line.startsWith("data: ")).length;
}

function errorMessage(error) {
  const status = error?.status ? `HTTP ${error.status} · ` : "";
  const code = error?.code ? `${error.code} · ` : "";
  return `${status}${code}${error?.message || "Unknown diagnostic failure"}`;
}

function wait(milliseconds) {
  return new Promise((resolve) => window.setTimeout(resolve, milliseconds));
}
