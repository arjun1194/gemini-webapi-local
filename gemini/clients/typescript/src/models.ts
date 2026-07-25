/** Repository-owned types for the stable localhost API boundary. */

export type ThinkingTier = "low" | "high" | "custom";
export type FileStatus = "uploading" | "processing" | "ready" | "failed";
export type ConversationStatus = "ready" | "busy" | "state_uncertain";
export type ResearchStatus =
  | "planning"
  | "starting"
  | "queued"
  | "running"
  | "completed"
  | "failed"
  | "state_uncertain";
export type MessageRole = "system" | "user" | "assistant";
export type NativeContentRole = "user" | "model";

export interface Health {
  readonly status: string;
  readonly service: string;
  readonly upstream: string;
  readonly unofficial: boolean;
  readonly cookieSyncConfigured: boolean;
}

export interface ModelCapabilities {
  readonly streaming: boolean;
  readonly statefulConversation: boolean;
  readonly systemInstruction: boolean;
  readonly imageInput: boolean;
  readonly documentInput: boolean;
  readonly audioInput: boolean;
  readonly extendedThinking: boolean;
  readonly thinkingTiers: readonly ThinkingTier[];
  readonly deepResearch: boolean;
  readonly deepResearchAccountDependent: boolean;
  readonly thinkingLevels: readonly number[];
}

export interface Model {
  readonly id: string;
  readonly created: number;
  readonly ownedBy: string;
  readonly capabilities: ModelCapabilities;
}

export interface ModelList {
  readonly data: readonly Model[];
}

export interface GeminiModel {
  readonly name: string;
  readonly displayName: string;
  readonly description: string;
  readonly supportedGenerationMethods: readonly string[];
  readonly capabilities: ModelCapabilities;
}

export interface GeminiModelList {
  readonly models: readonly GeminiModel[];
}

export interface UploadFile {
  readonly data: Blob;
  readonly filename: string;
  readonly mimeType: string;
  readonly reusable?: boolean;
}

export interface FileResource {
  readonly id: string;
  readonly filename: string;
  readonly mimeType: string;
  readonly size: number;
  readonly status: FileStatus;
  readonly createdAt: number;
  readonly expiresAt: number;
  readonly reusable: boolean;
  readonly failureReason: string | null;
  readonly deleted: boolean;
}

export interface CreateConversationRequest {
  readonly model?: string;
  readonly extendedThinking?: boolean;
  readonly systemInstruction?: string;
  readonly attachmentIds?: readonly string[];
}

export interface Conversation {
  readonly id: string;
  readonly model: string;
  readonly thinkingLevel: number;
  readonly thinkingTier: ThinkingTier;
  readonly extendedThinking: boolean;
  readonly status: ConversationStatus;
  readonly createdAt: number;
  readonly updatedAt: number;
  readonly expiresAt: number;
  readonly turnCount: number;
  readonly attachmentIds: readonly string[];
  readonly systemInstructionPresent: boolean;
  readonly deleted: boolean;
}

export type ContentPart =
  | { readonly type: "input_text"; readonly text: string }
  | { readonly type: "input_image"; readonly fileId: string }
  | { readonly type: "input_file"; readonly fileId: string };

export interface SendMessageRequest {
  readonly content: readonly ContentPart[];
  readonly attachmentIds?: readonly string[];
}

export interface AssistantMessage {
  readonly role: MessageRole;
  readonly content: string;
}

export interface MessageChoice {
  readonly index: number;
  readonly message: AssistantMessage;
  readonly finishReason: string;
}

export interface ConversationMessage {
  readonly id: string;
  readonly created: number;
  readonly conversationId: string;
  readonly model: string;
  readonly choices: readonly MessageChoice[];
  readonly conversation: Conversation;
}

export interface ResearchPlan {
  readonly title: string | null;
  readonly query: string | null;
  readonly steps: readonly string[];
  readonly eta: string | null;
  readonly confirmPrompt: string;
  readonly modifyPrompt: string | null;
}

export interface CreateResearchRequest {
  readonly prompt: string;
  readonly model?: string;
  readonly extendedThinking?: boolean;
  readonly sources?: readonly string[];
}

export interface Research {
  readonly id: string;
  readonly model: string;
  readonly thinkingLevel: number;
  readonly thinkingTier: ThinkingTier;
  readonly extendedThinking: boolean;
  readonly status: ResearchStatus;
  readonly prompt: string;
  readonly sources: readonly string[];
  readonly plan: ResearchPlan | null;
  readonly notes: readonly string[];
  readonly responseAvailable: boolean;
  readonly failureReason: string | null;
  readonly createdAt: number;
  readonly updatedAt: number;
}

export interface ResearchResponse {
  readonly id: string;
  readonly status: ResearchStatus;
  readonly model: string;
  readonly text: string;
}

export interface ChatMessage {
  readonly role: MessageRole;
  readonly content: string;
}

export interface CreateChatCompletionRequest {
  readonly messages: readonly ChatMessage[];
  readonly model?: string;
  readonly extendedThinking?: boolean;
}

export interface WebMetadata {
  readonly conversationId: string;
  readonly responseId: string;
  readonly unofficial: boolean;
}

export interface ChatCompletion {
  readonly id: string;
  readonly created: number;
  readonly model: string;
  readonly choices: readonly MessageChoice[];
  readonly webMetadata: WebMetadata;
}

export interface TextPart {
  readonly text: string;
}

export interface NativeContent {
  readonly role: NativeContentRole;
  readonly parts: readonly TextPart[];
}

export interface GenerateContentRequest {
  readonly contents: readonly NativeContent[];
  readonly systemInstruction?: readonly TextPart[];
  readonly extendedThinking?: boolean;
}

export interface GenerateCandidate {
  readonly content: NativeContent;
  readonly index: number;
  readonly finishReason: string | null;
}

export interface GenerateContentResponse {
  readonly candidates: readonly GenerateCandidate[];
  readonly modelVersion: string;
  readonly unofficial: boolean;
}

export interface StreamEvent {
  readonly delta: string;
  readonly model: string;
  readonly done: boolean;
  readonly conversationId: string | null;
  readonly conversation: Conversation | null;
}
