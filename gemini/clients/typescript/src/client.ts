import { GeminiDecodingError } from "./errors.js";
import type {
  ChatCompletion,
  Conversation,
  ConversationMessage,
  CreateChatCompletionRequest,
  CreateConversationRequest,
  CreateResearchRequest,
  FileResource,
  GeminiModelList,
  GenerateContentRequest,
  GenerateContentResponse,
  Health,
  ModelList,
  Research,
  ResearchResponse,
  SendMessageRequest,
  StreamEvent,
  UploadFile,
} from "./models.js";
import {
  FetchHttpTransport,
  type HttpRequest,
  type HttpTransport,
} from "./transport.js";
import {
  apiError,
  decodeChatCompletion,
  decodeConversation,
  decodeConversationMessage,
  decodeFile,
  decodeGeminiModels,
  decodeGenerateContent,
  decodeHealth,
  decodeModels,
  decodeResearch,
  decodeResearchResponse,
  nullableString,
  objectArray,
  objectValue,
  parseObject,
  string,
} from "./wire.js";

export interface GeminiApiClientOptions {
  readonly baseUrl?: string;
  readonly apiKey?: string;
  readonly transport?: HttpTransport;
}

export class GeminiApiClient {
  private readonly baseUrl: string;
  private readonly apiKey: string | undefined;
  private readonly transport: HttpTransport;

  constructor(options: GeminiApiClientOptions = {}) {
    const baseUrl = (options.baseUrl ?? "http://127.0.0.1:8787").replace(/\/+$/, "");
    if (baseUrl.length === 0) {
      throw new TypeError("baseUrl must not be empty");
    }
    this.baseUrl = baseUrl;
    this.apiKey = options.apiKey;
    this.transport = options.transport ?? new FetchHttpTransport();
  }

  async health(signal?: AbortSignal): Promise<Health> {
    return decodeHealth(await this.getJson("/health", signal));
  }

  async listModels(signal?: AbortSignal): Promise<ModelList> {
    return decodeModels(await this.getJson("/v1/models", signal));
  }

  async listGeminiModels(signal?: AbortSignal): Promise<GeminiModelList> {
    return decodeGeminiModels(await this.getJson("/v1beta/models", signal));
  }

  async uploadFile(upload: UploadFile, signal?: AbortSignal): Promise<FileResource> {
    if (upload.filename.length === 0 || upload.mimeType.length === 0) {
      throw new TypeError("filename and mimeType must not be empty");
    }
    const form = new FormData();
    form.append("reusable", String(upload.reusable ?? false));
    const data =
      upload.data.type === upload.mimeType
        ? upload.data
        : new Blob([upload.data], { type: upload.mimeType });
    form.append("file", data, upload.filename);
    return decodeFile(await this.requestJson("POST", "/v1/files", form, {}, signal));
  }

  async getFile(fileId: string, signal?: AbortSignal): Promise<FileResource> {
    return decodeFile(await this.getJson(`/v1/files/${id(fileId)}`, signal));
  }

  async deleteFile(fileId: string, signal?: AbortSignal): Promise<FileResource> {
    return decodeFile(
      await this.requestJson("DELETE", `/v1/files/${id(fileId)}`, undefined, {}, signal),
    );
  }

  async createConversation(
    request: CreateConversationRequest,
    signal?: AbortSignal,
  ): Promise<Conversation> {
    const body: Record<string, unknown> = {
      model: request.model ?? "gemini-3.5-flash",
      attachment_ids: request.attachmentIds ?? [],
    };
    put(body, "extended_thinking", request.extendedThinking);
    put(body, "system_instruction", request.systemInstruction);
    return decodeConversation(await this.postJson("/v1/conversations", body, {}, signal));
  }

  async getConversation(
    conversationId: string,
    signal?: AbortSignal,
  ): Promise<Conversation> {
    return decodeConversation(
      await this.getJson(`/v1/conversations/${id(conversationId)}`, signal),
    );
  }

  async deleteConversation(
    conversationId: string,
    signal?: AbortSignal,
  ): Promise<Conversation> {
    return decodeConversation(
      await this.requestJson(
        "DELETE",
        `/v1/conversations/${id(conversationId)}`,
        undefined,
        {},
        signal,
      ),
    );
  }

  async sendMessage(
    conversationId: string,
    request: SendMessageRequest,
    signal?: AbortSignal,
  ): Promise<ConversationMessage> {
    return decodeConversationMessage(
      await this.postJson(
        `/v1/conversations/${id(conversationId)}/messages`,
        messageBody(request, false),
        {},
        signal,
      ),
    );
  }

  streamMessage(
    conversationId: string,
    request: SendMessageRequest,
    signal?: AbortSignal,
  ): AsyncIterable<StreamEvent> {
    return this.openAiStream(
      `/v1/conversations/${id(conversationId)}/messages`,
      messageBody(request, true),
      signal,
    );
  }

  async createResearch(
    request: CreateResearchRequest,
    idempotencyKey: string,
    signal?: AbortSignal,
  ): Promise<Research> {
    if (idempotencyKey.length === 0) {
      throw new TypeError("idempotencyKey must not be empty");
    }
    return decodeResearch(
      await this.postJson(
        "/v1/research",
        {
          prompt: request.prompt,
          model: request.model ?? "gemini-3.1-pro",
          extended_thinking: request.extendedThinking ?? true,
          sources: request.sources ?? ["google_search"],
        },
        { "Idempotency-Key": idempotencyKey },
        signal,
      ),
    );
  }

  async getResearch(researchId: string, signal?: AbortSignal): Promise<Research> {
    return decodeResearch(await this.getJson(`/v1/research/${id(researchId)}`, signal));
  }

  async getResearchResponse(
    researchId: string,
    signal?: AbortSignal,
  ): Promise<ResearchResponse> {
    return decodeResearchResponse(
      await this.getJson(`/v1/research/${id(researchId)}/response`, signal),
    );
  }

  async createChatCompletion(
    request: CreateChatCompletionRequest,
    signal?: AbortSignal,
  ): Promise<ChatCompletion> {
    const body = chatBody(request, false);
    return decodeChatCompletion(await this.postJson("/v1/chat/completions", body, {}, signal));
  }

  streamChatCompletion(
    request: CreateChatCompletionRequest,
    signal?: AbortSignal,
  ): AsyncIterable<StreamEvent> {
    return this.openAiStream("/v1/chat/completions", chatBody(request, true), signal);
  }

  async generateContent(
    model: string,
    request: GenerateContentRequest,
    signal?: AbortSignal,
  ): Promise<GenerateContentResponse> {
    return decodeGenerateContent(
      await this.postJson(
        `/v1beta/models/${id(model)}:generateContent`,
        generateBody(request),
        {},
        signal,
      ),
    );
  }

  async *streamGenerateContent(
    model: string,
    request: GenerateContentRequest,
    signal?: AbortSignal,
  ): AsyncIterable<StreamEvent> {
    const events = await this.openStream(
      `/v1beta/models/${id(model)}:streamGenerateContent`,
      generateBody(request),
      signal,
    );
    for await (const data of events) {
      const response = decodeGenerateContent(parseObject(data));
      yield {
        delta: response.candidates
          .flatMap((candidate) => candidate.content.parts)
          .map((part) => part.text)
          .join(""),
        model: response.modelVersion,
        done: false,
        conversationId: null,
        conversation: null,
      };
    }
  }

  private async *openAiStream(
    path: string,
    body: Record<string, unknown>,
    signal?: AbortSignal,
  ): AsyncIterable<StreamEvent> {
    const events = await this.openStream(path, body, signal);
    for await (const data of events) {
      if (data === "[DONE]") {
        return;
      }
      const root = parseObject(data);
      if (root.error !== undefined) {
        throw apiError(200, data);
      }
      const choices = objectArray(root, "choices");
      const choice = choices[0];
      if (choices.length !== 1 || choice === undefined) {
        throw new GeminiDecodingError("stream choices must contain one item");
      }
      const delta = objectValue(choice.delta, "delta");
      const rawFinishReason = choice.finish_reason;
      if (rawFinishReason !== null && rawFinishReason !== undefined && typeof rawFinishReason !== "string") {
        throw new GeminiDecodingError("finish_reason must be a string or null");
      }
      yield {
        delta: nullableString({ content: delta.content ?? null }, "content") ?? "",
        model: string(root, "model"),
        done: rawFinishReason === "stop",
        conversationId:
          root.conversation_id === undefined
            ? null
            : string(root, "conversation_id"),
        conversation:
          root.conversation === undefined
            ? null
            : decodeConversation(objectValue(root.conversation, "conversation")),
      };
    }
  }

  private async openStream(
    path: string,
    body: Record<string, unknown>,
    signal?: AbortSignal,
  ): Promise<AsyncIterable<string>> {
    const request: HttpRequest = {
      method: "POST",
      url: `${this.baseUrl}${path}`,
      headers: this.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify(body),
      ...(signal === undefined ? {} : { signal }),
    };
    const response = await this.transport.stream(request);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw apiError(response.statusCode, response.errorBody);
    }
    return response.events;
  }

  private getJson(path: string, signal?: AbortSignal) {
    return this.requestJson("GET", path, undefined, {}, signal);
  }

  private postJson(
    path: string,
    body: Record<string, unknown>,
    extraHeaders: Readonly<Record<string, string>>,
    signal?: AbortSignal,
  ) {
    return this.requestJson("POST", path, JSON.stringify(body), {
      "Content-Type": "application/json",
      ...extraHeaders,
    }, signal);
  }

  private async requestJson(
    method: "GET" | "POST" | "DELETE",
    path: string,
    body: BodyInit | undefined,
    extraHeaders: Readonly<Record<string, string>>,
    signal?: AbortSignal,
  ) {
    const request: HttpRequest = {
      method,
      url: `${this.baseUrl}${path}`,
      headers: this.headers(extraHeaders),
      ...(body === undefined ? {} : { body }),
      ...(signal === undefined ? {} : { signal }),
    };
    const response = await this.transport.send(request);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw apiError(response.statusCode, response.body);
    }
    return parseObject(response.body);
  }

  private headers(extra: Readonly<Record<string, string>>): Record<string, string> {
    const headers: Record<string, string> = {
      Accept: "application/json, text/event-stream",
      ...extra,
    };
    if (this.apiKey !== undefined) {
      headers.Authorization = `Bearer ${this.apiKey}`;
    }
    return headers;
  }
}

function id(value: string): string {
  if (value.length === 0) {
    throw new TypeError("resource identifier must not be empty");
  }
  return encodeURIComponent(value);
}

function put(target: Record<string, unknown>, key: string, value: unknown): void {
  if (value !== undefined) {
    target[key] = value;
  }
}

function messageBody(
  request: SendMessageRequest,
  stream: boolean,
): Record<string, unknown> {
  return {
    content: request.content.map((part) =>
      part.type === "input_text"
        ? { type: part.type, text: part.text }
        : { type: part.type, file_id: part.fileId },
    ),
    attachment_ids: request.attachmentIds ?? [],
    stream,
  };
}

function chatBody(
  request: CreateChatCompletionRequest,
  stream: boolean,
): Record<string, unknown> {
  const body: Record<string, unknown> = {
    model: request.model ?? "gemini-3.5-flash",
    messages: request.messages,
    stream,
  };
  put(body, "extended_thinking", request.extendedThinking);
  return body;
}

function generateBody(request: GenerateContentRequest): Record<string, unknown> {
  const body: Record<string, unknown> = {
    contents: request.contents,
  };
  if (request.systemInstruction !== undefined) {
    body.systemInstruction = { parts: request.systemInstruction };
  }
  if (request.extendedThinking !== undefined) {
    body.generationConfig = { extendedThinking: request.extendedThinking };
  }
  return body;
}
