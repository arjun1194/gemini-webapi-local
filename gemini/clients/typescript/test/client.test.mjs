import assert from "node:assert/strict";
import test from "node:test";

import { GeminiApiClient, GeminiApiError } from "../dist/index.js";

const capabilities = {
  streaming: true,
  stateful_conversation: true,
  system_instruction: true,
  image_input: true,
  document_input: true,
  audio_input: true,
  extended_thinking: true,
  thinking_tiers: ["low", "high"],
  deep_research: false,
  deep_research_account_dependent: true,
  thinking_levels: [0, 1, 2, 3, 4],
};

class FakeTransport {
  requests = [];
  response = { statusCode: 200, body: "{}" };
  streamResponse = { statusCode: 200, events: empty(), errorBody: "" };

  async send(request) {
    this.requests.push(request);
    return this.response;
  }

  async stream(request) {
    this.requests.push(request);
    return this.streamResponse;
  }
}

async function* empty() {}

async function* events(values) {
  yield* values;
}

test("decodes model discovery into repository-owned types", async () => {
  const transport = new FakeTransport();
  transport.response = {
    statusCode: 200,
    body: JSON.stringify({
      object: "list",
      data: [
        {
          id: "gemini-3.5-flash",
          object: "model",
          created: 0,
          owned_by: "gemini-web-unofficial",
          capabilities,
        },
      ],
    }),
  };
  const client = new GeminiApiClient({ apiKey: "secret", transport });

  const result = await client.listModels();

  assert.equal(result.data[0].id, "gemini-3.5-flash");
  assert.equal(result.data[0].capabilities.audioInput, true);
  assert.deepEqual(result.data[0].capabilities.thinkingLevels, [0, 1, 2, 3, 4]);
  assert.equal(transport.requests[0].headers.Authorization, "Bearer secret");
});

test("streams owned deltas without exposing SSE wire chunks", async () => {
  const transport = new FakeTransport();
  transport.streamResponse = {
    statusCode: 200,
    errorBody: "",
    events: events([
      JSON.stringify({
        id: "chatcmpl-1",
        object: "chat.completion.chunk",
        created: 1,
        model: "gemini-3.5-flash",
        choices: [{ index: 0, delta: { content: "Hi" }, finish_reason: null }],
      }),
      JSON.stringify({
        id: "chatcmpl-1",
        object: "chat.completion.chunk",
        created: 1,
        model: "gemini-3.5-flash",
        choices: [{ index: 0, delta: {}, finish_reason: "stop" }],
      }),
      "[DONE]",
    ]),
  };
  const client = new GeminiApiClient({ transport });

  const received = [];
  for await (const event of client.streamChatCompletion({
    messages: [{ role: "user", content: "Hello" }],
  })) {
    received.push(event);
  }

  assert.equal(received[0].delta, "Hi");
  assert.equal(received[1].done, true);
});

test("maps the stable error envelope", async () => {
  const transport = new FakeTransport();
  transport.response = {
    statusCode: 404,
    body: JSON.stringify({
      error: {
        code: "conversation_not_found",
        type: "conversation_not_found",
        message: "Unknown conversation",
      },
    }),
  };
  const client = new GeminiApiClient({ transport });

  await assert.rejects(
    client.getConversation("missing"),
    (error) =>
      error instanceof GeminiApiError &&
      error.statusCode === 404 &&
      error.code === "conversation_not_found",
  );
});
