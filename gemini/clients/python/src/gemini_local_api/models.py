"""Repository-owned public API types.

These declarations deliberately do not import Google, OpenAI, or HTTP-library
models. Wire names are translated inside the client boundary.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path


class ThinkingTier(StrEnum):
    LOW = "low"
    HIGH = "high"
    CUSTOM = "custom"


class FileStatus(StrEnum):
    UPLOADING = "uploading"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


class ConversationStatus(StrEnum):
    READY = "ready"
    BUSY = "busy"
    STATE_UNCERTAIN = "state_uncertain"


class ResearchStatus(StrEnum):
    PLANNING = "planning"
    STARTING = "starting"
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    STATE_UNCERTAIN = "state_uncertain"


class MessageRole(StrEnum):
    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


class NativeContentRole(StrEnum):
    USER = "user"
    MODEL = "model"


@dataclass(frozen=True, slots=True)
class Health:
    status: str
    service: str
    upstream: str
    unofficial: bool
    cookie_sync_configured: bool


@dataclass(frozen=True, slots=True)
class ModelCapabilities:
    streaming: bool
    stateful_conversation: bool
    system_instruction: bool
    image_input: bool
    document_input: bool
    audio_input: bool
    extended_thinking: bool
    thinking_tiers: tuple[ThinkingTier, ...]
    deep_research: bool
    deep_research_account_dependent: bool
    thinking_levels: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Model:
    id: str
    created: int
    owned_by: str
    capabilities: ModelCapabilities


@dataclass(frozen=True, slots=True)
class ModelList:
    data: tuple[Model, ...]


@dataclass(frozen=True, slots=True)
class GeminiModel:
    name: str
    display_name: str
    description: str
    supported_generation_methods: tuple[str, ...]
    capabilities: ModelCapabilities


@dataclass(frozen=True, slots=True)
class GeminiModelList:
    models: tuple[GeminiModel, ...]


@dataclass(frozen=True, slots=True)
class UploadFile:
    path: Path
    mime_type: str
    reusable: bool = False


@dataclass(frozen=True, slots=True)
class FileResource:
    id: str
    filename: str
    mime_type: str
    size: int
    status: FileStatus
    created_at: int
    expires_at: int
    reusable: bool
    failure_reason: str | None
    deleted: bool = False


@dataclass(frozen=True, slots=True)
class CreateConversationRequest:
    model: str = "gemini-web-fast"
    extended_thinking: bool | None = None
    system_instruction: str | None = None
    attachment_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Conversation:
    id: str
    model: str
    thinking_level: int
    thinking_tier: ThinkingTier
    extended_thinking: bool
    status: ConversationStatus
    created_at: int
    updated_at: int
    expires_at: int
    turn_count: int
    attachment_ids: tuple[str, ...]
    system_instruction_present: bool
    deleted: bool = False


@dataclass(frozen=True, slots=True)
class InputText:
    text: str


@dataclass(frozen=True, slots=True)
class InputImage:
    file_id: str


@dataclass(frozen=True, slots=True)
class InputFile:
    file_id: str


ContentPart = InputText | InputImage | InputFile


@dataclass(frozen=True, slots=True)
class SendMessageRequest:
    content: tuple[ContentPart, ...]
    attachment_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class AssistantMessage:
    role: MessageRole
    content: str


@dataclass(frozen=True, slots=True)
class MessageChoice:
    index: int
    message: AssistantMessage
    finish_reason: str


@dataclass(frozen=True, slots=True)
class ConversationMessage:
    id: str
    created: int
    conversation_id: str
    model: str
    choices: tuple[MessageChoice, ...]
    conversation: Conversation


@dataclass(frozen=True, slots=True)
class ResearchPlan:
    title: str | None
    query: str | None
    steps: tuple[str, ...]
    eta: str | None
    confirm_prompt: str
    modify_prompt: str | None


@dataclass(frozen=True, slots=True)
class CreateResearchRequest:
    prompt: str
    model: str = "gemini-web-pro"
    extended_thinking: bool = True
    sources: tuple[str, ...] = ("google_search",)


@dataclass(frozen=True, slots=True)
class Research:
    id: str
    model: str
    thinking_level: int
    thinking_tier: ThinkingTier
    extended_thinking: bool
    status: ResearchStatus
    prompt: str
    sources: tuple[str, ...]
    plan: ResearchPlan | None
    notes: tuple[str, ...]
    response_available: bool
    failure_reason: str | None
    created_at: int
    updated_at: int


@dataclass(frozen=True, slots=True)
class ResearchResponse:
    id: str
    status: ResearchStatus
    model: str
    text: str


@dataclass(frozen=True, slots=True)
class ChatMessage:
    role: MessageRole
    content: str


@dataclass(frozen=True, slots=True)
class CreateChatCompletionRequest:
    messages: tuple[ChatMessage, ...]
    model: str = "gemini-web-fast"
    extended_thinking: bool | None = None


@dataclass(frozen=True, slots=True)
class WebMetadata:
    conversation_id: str
    response_id: str
    unofficial: bool


@dataclass(frozen=True, slots=True)
class ChatCompletion:
    id: str
    created: int
    model: str
    choices: tuple[MessageChoice, ...]
    web_metadata: WebMetadata


@dataclass(frozen=True, slots=True)
class TextPart:
    text: str


@dataclass(frozen=True, slots=True)
class NativeContent:
    role: NativeContentRole
    parts: tuple[TextPart, ...]


@dataclass(frozen=True, slots=True)
class GenerateContentRequest:
    contents: tuple[NativeContent, ...]
    system_instruction: tuple[TextPart, ...] = ()
    extended_thinking: bool | None = None


@dataclass(frozen=True, slots=True)
class GenerateCandidate:
    content: NativeContent
    index: int
    finish_reason: str | None


@dataclass(frozen=True, slots=True)
class GenerateContentResponse:
    candidates: tuple[GenerateCandidate, ...]
    model_version: str
    unofficial: bool


@dataclass(frozen=True, slots=True)
class StreamEvent:
    delta: str
    model: str
    done: bool
    conversation_id: str | None = None
    conversation: Conversation | None = None
