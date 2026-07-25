import { GeminiApiError, GeminiDecodingError } from "./errors.js";
import type {
  ChatCompletion,
  Conversation,
  ConversationMessage,
  FileResource,
  GeminiModelList,
  GenerateContentResponse,
  Health,
  MessageChoice,
  ModelCapabilities,
  ModelList,
  NativeContent,
  Research,
  ResearchResponse,
  ThinkingTier,
} from "./models.js";

export type JsonObject = Record<string, unknown>;

export function parseObject(text: string): JsonObject {
  let value: unknown;
  try {
    value = JSON.parse(text) as unknown;
  } catch (error: unknown) {
    throw new GeminiDecodingError("Server returned malformed JSON", { cause: error });
  }
  return objectValue(value, "response");
}

export function apiError(statusCode: number, text: string): GeminiApiError {
  try {
    const root = parseObject(text);
    const error = objectValue(root.error, "error");
    return new GeminiApiError(
      statusCode,
      stringValue(error.code, "error.code"),
      stringValue(error.message, "error.message"),
    );
  } catch (error: unknown) {
    if (error instanceof GeminiApiError) {
      return error;
    }
    return new GeminiApiError(
      statusCode,
      "http_error",
      `Local Gemini API returned HTTP ${statusCode}`,
    );
  }
}

export function decodeHealth(root: JsonObject): Health {
  return {
    status: string(root, "status"),
    service: string(root, "service"),
    upstream: string(root, "upstream"),
    unofficial: boolean(root, "unofficial"),
    cookieSyncConfigured: boolean(root, "cookie_sync_configured"),
  };
}

export function decodeCapabilities(value: unknown): ModelCapabilities {
  const root = objectValue(value, "capabilities");
  return {
    streaming: boolean(root, "streaming"),
    statefulConversation: boolean(root, "stateful_conversation"),
    systemInstruction: boolean(root, "system_instruction"),
    imageInput: boolean(root, "image_input"),
    documentInput: boolean(root, "document_input"),
    audioInput: boolean(root, "audio_input"),
    extendedThinking: boolean(root, "extended_thinking"),
    thinkingTiers: array(root, "thinking_tiers").map((item) =>
      thinkingTier(stringValue(item, "thinking_tiers[]")),
    ),
    deepResearch: boolean(root, "deep_research"),
    deepResearchAccountDependent: boolean(
      root,
      "deep_research_account_dependent",
    ),
    thinkingLevels: array(root, "thinking_levels").map((item) =>
      integerValue(item, "thinking_levels[]"),
    ),
  };
}

export function decodeModels(root: JsonObject): ModelList {
  return {
    data: objectArray(root, "data").map((item) => ({
      id: string(item, "id"),
      created: integer(item, "created"),
      ownedBy: string(item, "owned_by"),
      capabilities: decodeCapabilities(item.capabilities),
    })),
  };
}

export function decodeGeminiModels(root: JsonObject): GeminiModelList {
  return {
    models: objectArray(root, "models").map((item) => ({
      name: string(item, "name"),
      displayName: string(item, "displayName"),
      description: string(item, "description"),
      supportedGenerationMethods: array(item, "supportedGenerationMethods").map(
        (value) => stringValue(value, "supportedGenerationMethods[]"),
      ),
      capabilities: decodeCapabilities(item.capabilities),
    })),
  };
}

export function decodeFile(root: JsonObject): FileResource {
  return {
    id: string(root, "id"),
    filename: string(root, "filename"),
    mimeType: string(root, "mime_type"),
    size: integer(root, "size"),
    status: fileStatus(string(root, "status")),
    createdAt: integer(root, "created_at"),
    expiresAt: integer(root, "expires_at"),
    reusable: boolean(root, "reusable"),
    failureReason: nullableString(root, "failure_reason"),
    deleted: optionalBoolean(root, "deleted", false),
  };
}

export function decodeConversation(root: JsonObject): Conversation {
  return {
    id: string(root, "id"),
    model: string(root, "model"),
    thinkingLevel: integer(root, "thinking_level"),
    thinkingTier: thinkingTier(string(root, "thinking_tier")),
    extendedThinking: boolean(root, "extended_thinking"),
    status: conversationStatus(string(root, "status")),
    createdAt: integer(root, "created_at"),
    updatedAt: integer(root, "updated_at"),
    expiresAt: integer(root, "expires_at"),
    turnCount: integer(root, "turn_count"),
    attachmentIds: array(root, "attachment_ids").map((item) =>
      stringValue(item, "attachment_ids[]"),
    ),
    systemInstructionPresent: boolean(root, "system_instruction_present"),
    deleted: optionalBoolean(root, "deleted", false),
  };
}

function decodeChoice(root: JsonObject): MessageChoice {
  const message = objectValue(root.message, "message");
  return {
    index: integer(root, "index"),
    message: {
      role: messageRole(string(message, "role")),
      content: string(message, "content"),
    },
    finishReason: string(root, "finish_reason"),
  };
}

export function decodeConversationMessage(root: JsonObject): ConversationMessage {
  return {
    id: string(root, "id"),
    created: integer(root, "created"),
    conversationId: string(root, "conversation_id"),
    model: string(root, "model"),
    choices: objectArray(root, "choices").map(decodeChoice),
    conversation: decodeConversation(objectValue(root.conversation, "conversation")),
  };
}

export function decodeResearch(root: JsonObject): Research {
  const rawPlan = root.plan;
  const plan =
    rawPlan === null
      ? null
      : (() => {
          const value = objectValue(rawPlan, "plan");
          return {
            title: nullableString(value, "title"),
            query: nullableString(value, "query"),
            steps: array(value, "steps").map((item) =>
              stringValue(item, "steps[]"),
            ),
            eta: nullableString(value, "eta"),
            confirmPrompt: string(value, "confirm_prompt"),
            modifyPrompt: nullableString(value, "modify_prompt"),
          };
        })();
  return {
    id: string(root, "id"),
    model: string(root, "model"),
    thinkingLevel: integer(root, "thinking_level"),
    thinkingTier: thinkingTier(string(root, "thinking_tier")),
    extendedThinking: boolean(root, "extended_thinking"),
    status: researchStatus(string(root, "status")),
    prompt: string(root, "prompt"),
    sources: array(root, "sources").map((item) => stringValue(item, "sources[]")),
    plan,
    notes: array(root, "notes").map((item) => stringValue(item, "notes[]")),
    responseAvailable: boolean(root, "response_available"),
    failureReason: nullableString(root, "failure_reason"),
    createdAt: integer(root, "created_at"),
    updatedAt: integer(root, "updated_at"),
  };
}

export function decodeResearchResponse(root: JsonObject): ResearchResponse {
  const response = objectValue(root.response, "response");
  return {
    id: string(root, "id"),
    status: researchStatus(string(root, "status")),
    model: string(root, "model"),
    text: string(response, "text"),
  };
}

export function decodeChatCompletion(root: JsonObject): ChatCompletion {
  const metadata = objectValue(root.x_gemini_web, "x_gemini_web");
  return {
    id: string(root, "id"),
    created: integer(root, "created"),
    model: string(root, "model"),
    choices: objectArray(root, "choices").map(decodeChoice),
    webMetadata: {
      conversationId: string(metadata, "conversation_id"),
      responseId: string(metadata, "response_id"),
      unofficial: boolean(metadata, "unofficial"),
    },
  };
}

function decodeNativeContent(value: unknown): NativeContent {
  const root = objectValue(value, "content");
  return {
    role: nativeContentRole(string(root, "role")),
    parts: objectArray(root, "parts").map((item) => ({
      text: string(item, "text"),
    })),
  };
}

export function decodeGenerateContent(root: JsonObject): GenerateContentResponse {
  return {
    candidates: objectArray(root, "candidates").map((item) => ({
      content: decodeNativeContent(item.content),
      index: integer(item, "index"),
      finishReason: optionalNullableString(item, "finishReason", null),
    })),
    modelVersion: string(root, "modelVersion"),
    unofficial: optionalBoolean(root, "xGeminiWebUnofficial", false),
  };
}

export function objectValue(value: unknown, name: string): JsonObject {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new GeminiDecodingError(`${name} must be an object`);
  }
  return value as JsonObject;
}

export function objectArray(root: JsonObject, key: string): JsonObject[] {
  return array(root, key).map((item) => objectValue(item, `${key}[]`));
}

export function array(root: JsonObject, key: string): unknown[] {
  const value = root[key];
  if (!Array.isArray(value)) {
    throw new GeminiDecodingError(`${key} must be an array`);
  }
  return value;
}

export function string(root: JsonObject, key: string): string {
  return stringValue(root[key], key);
}

export function stringValue(value: unknown, name: string): string {
  if (typeof value !== "string") {
    throw new GeminiDecodingError(`${name} must be a string`);
  }
  return value;
}

export function nullableString(root: JsonObject, key: string): string | null {
  const value = root[key];
  return value === null ? null : stringValue(value, key);
}

export function optionalNullableString(
  root: JsonObject,
  key: string,
  fallback: string | null,
): string | null {
  return root[key] === undefined ? fallback : nullableString(root, key);
}

export function integer(root: JsonObject, key: string): number {
  return integerValue(root[key], key);
}

export function integerValue(value: unknown, name: string): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value)) {
    throw new GeminiDecodingError(`${name} must be a safe integer`);
  }
  return value;
}

export function boolean(root: JsonObject, key: string): boolean {
  const value = root[key];
  if (typeof value !== "boolean") {
    throw new GeminiDecodingError(`${key} must be a boolean`);
  }
  return value;
}

export function optionalBoolean(
  root: JsonObject,
  key: string,
  fallback: boolean,
): boolean {
  return root[key] === undefined ? fallback : boolean(root, key);
}

function oneOf<T extends string>(value: string, values: readonly T[], name: string): T {
  if (!values.includes(value as T)) {
    throw new GeminiDecodingError(`${name} has unsupported value: ${value}`);
  }
  return value as T;
}

function thinkingTier(value: string): ThinkingTier {
  return oneOf(value, ["low", "high", "custom"], "thinking_tier");
}

function fileStatus(value: string): FileResource["status"] {
  return oneOf(value, ["uploading", "processing", "ready", "failed"], "status");
}

function conversationStatus(value: string): Conversation["status"] {
  return oneOf(value, ["ready", "busy", "state_uncertain"], "status");
}

function researchStatus(value: string): Research["status"] {
  return oneOf(
    value,
    ["planning", "starting", "queued", "running", "completed", "failed", "state_uncertain"],
    "status",
  );
}

function messageRole(value: string): MessageChoice["message"]["role"] {
  return oneOf(value, ["system", "user", "assistant"], "role");
}

function nativeContentRole(value: string): NativeContent["role"] {
  return oneOf(value, ["user", "model"], "role");
}
