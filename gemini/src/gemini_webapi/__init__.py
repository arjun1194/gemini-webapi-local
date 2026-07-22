"""Unofficial, local-only Gemini Web adapter."""

from .client import GeminiClient, GeminiConversation
from .config import Settings
from .models import (
    ConversationInfo,
    ConversationStatus,
    ContentPart,
    FileResource,
    FileStatus,
    GeminiResponse,
    InputFile,
    InputImage,
    InputText,
    ModelCapabilities,
    ResearchInfo,
    ResearchPlan,
    ResearchStatus,
    StreamEvent,
    ThinkingTier,
)

__all__ = [
    "GeminiClient",
    "GeminiConversation",
    "ConversationInfo",
    "ConversationStatus",
    "ContentPart",
    "FileResource",
    "FileStatus",
    "GeminiResponse",
    "InputFile",
    "InputImage",
    "InputText",
    "ModelCapabilities",
    "ResearchInfo",
    "ResearchPlan",
    "ResearchStatus",
    "Settings",
    "StreamEvent",
    "ThinkingTier",
]

__version__ = "0.3.0"
