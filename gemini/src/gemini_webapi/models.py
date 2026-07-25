"""Typed public models and stable local model aliases."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
import re
import threading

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
    upstream_model_id: str | None = field(default=None, repr=False)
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
    audio_input: bool = True
    extended_thinking: bool = True
    thinking_tiers: tuple[str, ...] = (ThinkingTier.LOW, ThinkingTier.HIGH)
    deep_research: bool = True
    deep_research_account_dependent: bool = True
    # Kept for clients that previously used the private 0..4 selector directly.
    thinking_levels: tuple[int, ...] = (0, 1, 2, 3, 4)


@dataclass(frozen=True, slots=True)
class DiscoveredModel:
    """Validated model metadata captured from Gemini's rendered selector."""

    display_name: str
    description: str
    upstream_model_id: str


FALLBACK_MODELS: tuple[ModelSpec, ...] = (
    ModelSpec(
        "gemini-web-fast",
        ModelMode.FAST,
        LOW_THINKING_LEVEL,
        "Flash (latest)",
        "Current Gemini Web Flash model",
    ),
    ModelSpec(
        "gemini-web-thinking",
        ModelMode.THINKING,
        HIGH_THINKING_LEVEL,
        "Thinking (latest)",
        "Current Gemini Web Thinking model",
    ),
    ModelSpec(
        "gemini-web-pro",
        ModelMode.PRO,
        LOW_THINKING_LEVEL,
        "Pro (latest)",
        "Current Gemini Web Pro model; account entitlement applies",
        supports_deep_research=True,
    ),
)

# Compatibility view for integrations that imported the old constant directly.
# Runtime discovery and request resolution use ModelCatalog instead.
MODELS: dict[str, ModelSpec] = {model.id: model for model in FALLBACK_MODELS}

MODEL_ALIASES: dict[str, ModelMode] = {
    "gemini-web-fast": ModelMode.FAST,
    "gemini-web-thinking": ModelMode.THINKING,
    "gemini-web-pro": ModelMode.PRO,
    "gemini-web-flash-lite": ModelMode.FLASH_LITE,
    # Historical names remain stable aliases, not pinned version identifiers.
    "gemini-web-auto": ModelMode.FAST,
    "gemini-web-dynamic-thinking": ModelMode.THINKING,
}
_ALIAS_DEFAULT_LEVELS: dict[str, int] = {
    "gemini-web-thinking": HIGH_THINKING_LEVEL,
    "gemini-web-dynamic-thinking": HIGH_THINKING_LEVEL,
}

DEFAULT_MODEL = "gemini-web-fast"
DEFAULT_RESEARCH_MODEL = "gemini-web-pro"
_THINK_SUFFIX = re.compile(r"^(?P<name>.+)@think=(?P<level>[0-4])$")
_UPSTREAM_MODEL_ID = re.compile(r"^[0-9a-f]{16}$")
_MODEL_ID_COMPONENT = re.compile(r"[^a-z0-9.]+")


class ModelCatalog:
    """Thread-safe current-account model catalog with stable family aliases."""

    def __init__(self, fallbacks: tuple[ModelSpec, ...] = FALLBACK_MODELS) -> None:
        self._fallbacks = fallbacks
        self._discovered: dict[str, ModelSpec] = {}
        self._lock = threading.RLock()

    def models(self) -> tuple[ModelSpec, ...]:
        with self._lock:
            discovered = tuple(self._discovered.values())
            covered_modes = {model.mode for model in discovered}
            fallbacks = tuple(
                model for model in self._fallbacks if model.mode not in covered_modes
            )
            return discovered + fallbacks

    def update(
        self,
        discoveries: tuple[DiscoveredModel, ...],
        *,
        complete: bool,
    ) -> tuple[ModelSpec, ...]:
        if not discoveries:
            raise ValueError("model discovery must contain at least one model")
        discovered: dict[str, ModelSpec] = {}
        upstream_ids: set[str] = set()
        for item in discoveries:
            spec = _model_spec_from_discovery(item)
            if spec.id in discovered:
                raise ValueError(f"model discovery contains duplicate id: {spec.id}")
            if item.upstream_model_id in upstream_ids:
                raise ValueError("model discovery contains duplicate upstream identifiers")
            discovered[spec.id] = spec
            upstream_ids.add(item.upstream_model_id)
        with self._lock:
            if complete:
                self._discovered = discovered
            else:
                self._discovered.update(discovered)
            return self.models()

    def resolve(self, model_id: str) -> tuple[ModelSpec, int]:
        match = _THINK_SUFFIX.fullmatch(model_id)
        thinking_override = int(match.group("level")) if match else None
        requested_name = match.group("name") if match else model_id
        alias_mode = MODEL_ALIASES.get(requested_name)
        models = self.models()
        if alias_mode is None:
            spec = next((model for model in models if model.id == requested_name), None)
        else:
            spec = next((model for model in models if model.mode is alias_mode), None)
        if spec is None:
            raise ModelNotFoundError(f"Unknown model: {requested_name}")
        level = (
            _ALIAS_DEFAULT_LEVELS.get(requested_name, spec.default_thinking_level)
            if thinking_override is None
            else thinking_override
        )
        return spec, level


DEFAULT_MODEL_CATALOG = ModelCatalog()


def resolve_model(
    model_id: str,
    catalog: ModelCatalog = DEFAULT_MODEL_CATALOG,
) -> tuple[ModelSpec, int]:
    return catalog.resolve(model_id)


def normalize_discovered_model_id(display_name: str) -> str:
    name = display_name.strip().lower()
    if name.startswith("gemini "):
        name = name.removeprefix("gemini ")
    component = _MODEL_ID_COMPONENT.sub("-", name).strip("-")
    if not component or len(component) > 96:
        raise ValueError("model display name cannot be normalized safely")
    return f"gemini-{component}"


def _model_spec_from_discovery(model: DiscoveredModel) -> ModelSpec:
    if not _UPSTREAM_MODEL_ID.fullmatch(model.upstream_model_id):
        raise ValueError("upstream model id must be 16 lowercase hexadecimal characters")
    display_name = model.display_name.strip()
    description = model.description.strip()
    if not display_name or len(display_name) > 80:
        raise ValueError("model display name must contain 1 through 80 characters")
    if len(description) > 240:
        raise ValueError("model description must contain at most 240 characters")
    if any(ord(character) < 32 for character in display_name + description):
        raise ValueError("model metadata must not contain control characters")
    lowered = display_name.lower()
    if "flash-lite" in lowered or "flash lite" in lowered:
        mode = ModelMode.FLASH_LITE
    elif "thinking" in lowered:
        mode = ModelMode.THINKING
    elif "pro" in lowered:
        mode = ModelMode.PRO
    elif "flash" in lowered:
        mode = ModelMode.FAST
    else:
        mode = ModelMode.AUTO
    default_level = (
        HIGH_THINKING_LEVEL if mode is ModelMode.THINKING else LOW_THINKING_LEVEL
    )
    return ModelSpec(
        id=normalize_discovered_model_id(display_name),
        mode=mode,
        default_thinking_level=default_level,
        display_name=display_name,
        description=description or "Available in the current Gemini Web model selector",
        upstream_model_id=model.upstream_model_id,
        supports_deep_research=mode is ModelMode.PRO,
    )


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
    catalog: ModelCatalog = DEFAULT_MODEL_CATALOG,
) -> tuple[ModelSpec, int]:
    """Resolve the currently verified Gemini Web Deep Research combination."""

    spec, model_level = resolve_model(model_id, catalog)
    if extended_thinking is None and thinking_level is None:
        extended_thinking = True
    resolved_level = resolve_thinking_level(
        model_level,
        extended_thinking=extended_thinking,
        thinking_level=thinking_level,
    )
    if not spec.supports_deep_research or resolved_level != HIGH_THINKING_LEVEL:
        raise ValueError(
            "Deep Research currently requires a Pro model from the Gemini Web "
            "selector with extended_thinking=true"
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
