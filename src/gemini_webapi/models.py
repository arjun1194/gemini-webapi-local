"""Typed public models and stable local model aliases."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
import re

from .errors import ModelNotFoundError


class ModelMode(IntEnum):
    FAST = 1
    THINKING = 2
    PRO = 3
    AUTO = 4
    FAST_DYNAMIC_THINKING = 5
    FLASH_LITE = 6


class ThinkingTier(StrEnum):
    LOW = "low"
    HIGH = "high"


LOW_THINKING_LEVEL = 4
HIGH_THINKING_LEVEL = 0


@dataclass(frozen=True, slots=True)
class ModelSpec:
    id: str
    mode: ModelMode
    default_thinking_level: int
    display_name: str
    description: str
    upstream_model_id: str = field(repr=False)
    upstream_capacity: int = field(default=2, repr=False)
    supports_deep_research: bool = False

    @property
    def capabilities(self) -> "ModelCapabilities":
        return ModelCapabilities(deep_research=self.supports_deep_research)


@dataclass(frozen=True, slots=True)
class ModelCapabilities:
    streaming: bool = True
    stateful_conversation: bool = True
    system_instruction: bool = True
    image_input: bool = True
    document_input: bool = True
    extended_thinking: bool = True
    thinking_tiers: tuple[str, ...] = (ThinkingTier.LOW, ThinkingTier.HIGH)
    deep_research: bool = True
    deep_research_account_dependent: bool = True
    # Kept for clients that previously used the private 0..4 selector directly.
    thinking_levels: tuple[int, ...] = (0, 1, 2, 3, 4)


MODELS: dict[str, ModelSpec] = {
    "gemini-3.1-flash-lite": ModelSpec(
        "gemini-3.1-flash-lite",
        ModelMode.FLASH_LITE,
        LOW_THINKING_LEVEL,
        "3.1 Flash-Lite",
        "Fastest answers",
        "8c46e95b1a07cecc",
    ),
    "gemini-3.5-flash": ModelSpec(
        "gemini-3.5-flash",
        ModelMode.FAST,
        LOW_THINKING_LEVEL,
        "3.5 Flash",
        "All-around help",
        "56fdd199312815e2",
    ),
    "gemini-3.1-pro": ModelSpec(
        "gemini-3.1-pro",
        ModelMode.PRO,
        LOW_THINKING_LEVEL,
        "3.1 Pro",
        "Advanced maths and code; account entitlement applies",
        "e6fa609c3fa255c0",
        supports_deep_research=True,
    ),
}

MODEL_ALIASES: dict[str, str] = {
    "gemini-web-fast": "gemini-3.5-flash",
    "gemini-web-thinking": "gemini-3.5-flash",
    "gemini-web-pro": "gemini-3.1-pro",
    "gemini-web-flash-lite": "gemini-3.1-flash-lite",
    # Historical modes that are no longer advertised by Gemini's current picker.
    "gemini-web-auto": "gemini-3.5-flash",
    "gemini-web-dynamic-thinking": "gemini-3.5-flash",
}
_ALIAS_DEFAULT_LEVELS: dict[str, int] = {
    "gemini-web-thinking": HIGH_THINKING_LEVEL,
    "gemini-web-dynamic-thinking": HIGH_THINKING_LEVEL,
}

DEFAULT_MODEL = "gemini-3.5-flash"
DEFAULT_RESEARCH_MODEL = "gemini-3.1-pro"
_THINK_SUFFIX = re.compile(r"^(?P<name>.+)@think=(?P<level>[0-4])$")


def resolve_model(model_id: str) -> tuple[ModelSpec, int]:
    match = _THINK_SUFFIX.fullmatch(model_id)
    thinking_override = int(match.group("level")) if match else None
    requested_name = match.group("name") if match else model_id
    name = MODEL_ALIASES.get(requested_name, requested_name)
    try:
        spec = MODELS[name]
    except KeyError as exc:
        raise ModelNotFoundError(f"Unknown model: {name}") from exc
    level = (
        _ALIAS_DEFAULT_LEVELS.get(requested_name, spec.default_thinking_level)
        if thinking_override is None
        else thinking_override
    )
    return spec, level


def resolve_thinking_level(
    default_level: int,
    *,
    extended_thinking: bool | None = None,
    thinking_level: int | None = None,
) -> int:
    """Resolve the stable low/high flag while retaining the old raw selector."""

    if extended_thinking is not None and not isinstance(extended_thinking, bool):
        raise ValueError("extended_thinking must be a boolean")
    if thinking_level is not None:
        if isinstance(thinking_level, bool) or not isinstance(thinking_level, int):
            raise ValueError("thinking_level must be an integer from 0 through 4")
        if not 0 <= thinking_level <= 4:
            raise ValueError("thinking_level must be between 0 and 4")
        if extended_thinking is not None:
            expected = HIGH_THINKING_LEVEL if extended_thinking else LOW_THINKING_LEVEL
            if thinking_level != expected:
                raise ValueError(
                    "extended_thinking conflicts with the legacy thinking_level value"
                )
        return thinking_level
    if extended_thinking is None:
        return default_level
    return HIGH_THINKING_LEVEL if extended_thinking else LOW_THINKING_LEVEL


def resolve_research_model(
    model_id: str = DEFAULT_RESEARCH_MODEL,
    *,
    extended_thinking: bool | None = None,
    thinking_level: int | None = None,
) -> tuple[ModelSpec, int]:
    """Resolve the currently verified Gemini Web Deep Research combination."""

    spec, model_level = resolve_model(model_id)
    if extended_thinking is None and thinking_level is None:
        extended_thinking = True
    resolved_level = resolve_thinking_level(
        model_level,
        extended_thinking=extended_thinking,
        thinking_level=thinking_level,
    )
    if not spec.supports_deep_research or resolved_level != HIGH_THINKING_LEVEL:
        raise ValueError(
            "Deep Research currently requires model='gemini-3.1-pro' with "
            "extended_thinking=true"
        )
    return spec, resolved_level


def thinking_tier(level: int) -> str:
    if level == HIGH_THINKING_LEVEL:
        return ThinkingTier.HIGH
    if level == LOW_THINKING_LEVEL:
        return ThinkingTier.LOW
    return "custom"


@dataclass(frozen=True, slots=True)
class ConversationState:
    conversation_id: str = ""
    response_id: str = ""
    choice_id: str = ""


@dataclass(frozen=True, slots=True)
class Candidate:
    choice_id: str
    text: str


@dataclass(frozen=True, slots=True)
class GeminiResponse:
    text: str
    candidates: tuple[Candidate, ...]
    state: ConversationState
    model: str


@dataclass(frozen=True, slots=True)
class StreamEvent:
    delta: str
    text: str
    state: ConversationState
    model: str
    done: bool = False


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


class FileStatus(StrEnum):
    UPLOADING = "uploading"
    PROCESSING = "processing"
    READY = "ready"
    FAILED = "failed"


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
    failure_reason: str | None = None


class ConversationStatus(StrEnum):
    READY = "ready"
    BUSY = "busy"
    STATE_UNCERTAIN = "state_uncertain"


@dataclass(frozen=True, slots=True)
class ConversationInfo:
    id: str
    model: str
    thinking_level: int
    status: ConversationStatus
    created_at: int
    updated_at: int
    expires_at: int
    turn_count: int
    attachment_ids: tuple[str, ...]
    system_instruction_present: bool


class ResearchStatus(StrEnum):
    PLANNING = "planning"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    STARTING = "starting"
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    STATE_UNCERTAIN = "state_uncertain"


@dataclass(frozen=True, slots=True)
class ResearchPlan:
    upstream_research_id: str | None
    title: str | None
    query: str | None
    steps: tuple[str, ...]
    eta_text: str | None
    confirm_prompt: str
    modify_prompt: str | None = None


@dataclass(frozen=True, slots=True)
class ResearchInfo:
    id: str
    model: str
    thinking_level: int
    status: ResearchStatus
    prompt: str
    plan: ResearchPlan | None
    state: ConversationState
    created_at: int
    updated_at: int
    notes: tuple[str, ...] = ()
    result_text: str | None = None
    failure_reason: str | None = None


@dataclass(slots=True)
class ParsedSnapshot:
    text: str
    candidates: list[Candidate] = field(default_factory=list)
    state: ConversationState = field(default_factory=ConversationState)
    research_plan: ResearchPlan | None = None
    upstream_research_id: str | None = None
