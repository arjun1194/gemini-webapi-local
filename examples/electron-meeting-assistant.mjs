/**
 * Complete public-API lifecycle for an Electron main process or trusted Node 18+ service.
 * No Google cookie, secret file, internal route, OCR, or private Gemini detail is used.
 */

import { readFile } from "node:fs/promises";
import { basename } from "node:path";

const baseUrl = process.env.GEMINI_WEB_BASE_URL ?? "http://127.0.0.1:8787";
const apiKey = process.env.GEMINI_WEB_LOCAL_API_KEY ?? "local";

async function api(path, options = {}) {
  const headers = new Headers(options.headers);
  headers.set("Authorization", `Bearer ${apiKey}`);
  const response = await fetch(`${baseUrl}${path}`, { ...options, headers });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    const error = new Error(body?.error?.message ?? `Local Gemini request failed (${response.status})`);
    error.code = body?.error?.code ?? "local_gemini_error";
    error.status = response.status;
    throw error;
  }
  return response;
}

async function uploadOriginal(path, mimeType) {
  const bytes = await readFile(path);
  const form = new FormData();
  form.append("file", new Blob([bytes], { type: mimeType }), basename(path));
  // Reusable files are deleted explicitly in finally. With false, deleting the
  // owning conversation releases them automatically.
  form.append("reusable", "true");
  const response = await api("/v1/files", { method: "POST", body: form });
  return response.json();
}

async function createConversation(resumeFileId) {
  const response = await api("/v1/conversations", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      model: "gemini-3.5-flash",
      extended_thinking: true,
      system_instruction:
        "You are a real-time interview copilot. Answer directly, preserve valid Markdown, " +
        "and include a valid fenced Mermaid diagram for implementation, design, debugging, " +
        "or system-design questions. Do not claim to see content that was not provided.",
      attachment_ids: [resumeFileId],
    }),
  });
  return response.json();
}

async function sendText(conversationId, text) {
  const response = await api(`/v1/conversations/${conversationId}/messages`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      content: [{ type: "input_text", text }],
      stream: false,
    }),
  });
  const body = await response.json();
  return body.choices[0].message.content;
}

async function* parseSse(response) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const events = buffer.split(/\r?\n\r?\n/);
      buffer = events.pop() ?? "";
      for (const event of events) {
        const payload = event
          .split(/\r?\n/)
          .filter((line) => line.startsWith("data:"))
          .map((line) => line.slice(5).trimStart())
          .join("\n");
        if (!payload) continue;
        if (payload === "[DONE]") return;
        yield JSON.parse(payload);
      }
      if (done) break;
    }
  } finally {
    reader.releaseLock();
  }
}

async function streamScreenshot(conversationId, screenshotFileId, onDelta, signal) {
  const response = await api(`/v1/conversations/${conversationId}/messages`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    signal,
    body: JSON.stringify({
      content: [
        { type: "input_text", text: "Answer the question visible in this screenshot." },
        { type: "input_image", file_id: screenshotFileId },
      ],
      stream: true,
    }),
  });
  let text = "";
  for await (const event of parseSse(response)) {
    if (event.error) {
      const error = new Error(event.error.message);
      error.code = event.error.code;
      throw error;
    }
    const delta = event.choices?.[0]?.delta?.content;
    if (delta) {
      text += delta; // Preserve raw Markdown and Mermaid source exactly.
      onDelta(delta);
    }
  }
  return text;
}

async function deleteResource(path) {
  const response = await api(path, { method: "DELETE" });
  await response.arrayBuffer();
}

export async function runMeeting({ resumePath, screenshotPath, onDelta, signal }) {
  let resume;
  let screenshot;
  let conversation;
  try {
    resume = await uploadOriginal(resumePath, "application/pdf");
    conversation = await createConversation(resume.id);

    const introduction = await sendText(
      conversation.id,
      "Give me a concise introduction grounded in my resume.",
    );
    const strengths = await sendText(
      conversation.id,
      "Which two experiences should I emphasize for a backend role?",
    );

    screenshot = await uploadOriginal(screenshotPath, "image/png");
    const screenshotAnswer = await streamScreenshot(
      conversation.id,
      screenshot.id,
      onDelta,
      signal,
    );
    return { introduction, strengths, screenshotAnswer };
  } finally {
    // A cancelled/partial stream may mark the conversation state_uncertain. It is
    // still safe to delete; never retry or replay that turn automatically.
    if (conversation) {
      await deleteResource(`/v1/conversations/${conversation.id}`).catch(() => {});
    }
    if (screenshot) {
      await deleteResource(`/v1/files/${screenshot.id}`).catch(() => {});
    }
    if (resume) {
      await deleteResource(`/v1/files/${resume.id}`).catch(() => {});
    }
  }
}

// Example from Electron main:
// await runMeeting({ resumePath, screenshotPath, onDelta: delta => win.webContents.send("ai-delta", delta) });
