"""Repository-owned type-safe client for Gemini Web API Local."""

from .client import GeminiApiClient
from .errors import GeminiApiError, GeminiDecodingError, GeminiTransportError
from .models import (
    AssistantMessage,
    ChatCompletion,
    ChatMessage,
    ContentPart,
    Conversation,
    ConversationMessage,
    ConversationStatus,
    CreateChatCompletionRequest,
    CreateConversationRequest,
    CreateResearchRequest,
    FileResource,
    FileStatus,
    GeminiModel,
    GeminiModelList,
    GenerateCandidate,
    GenerateContentRequest,
    GenerateContentResponse,
    Health,
    InputFile,
    InputImage,
    InputText,
    MessageChoice,
    MessageRole,
    Model,
    ModelCapabilities,
    ModelList,
    NativeContent,
    NativeContentRole,
    Research,
    ResearchPlan,
    ResearchResponse,
    ResearchStatus,
    SendMessageRequest,
    StreamEvent,
    TextPart,
    ThinkingTier,
    UploadFile,
    WebMetadata,
)
from .transport import HttpRequest, HttpResponse, HttpTransport, StreamResponse

__all__ = [name for name in globals() if not name.startswith("_")]
