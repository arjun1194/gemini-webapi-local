"""Strict translation between wire JSON and repository-owned models."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import json
from typing import NoReturn

from .errors import GeminiApiError, GeminiDecodingError
from .models import (
    AssistantMessage,
    ChatCompletion,
    Conversation,
    ConversationMessage,
    ConversationStatus,
    FileResource,
    FileStatus,
    GeminiModel,
    GeminiModelList,
    GenerateCandidate,
    GenerateContentResponse,
    Health,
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
    TextPart,
    ThinkingTier,
    WebMetadata,
)


JsonObject = Mapping[str, object]


def load_object(data: bytes) -> JsonObject:
    try:
        value = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise GeminiDecodingError("Server returned malformed JSON") from error
    return object_value(value, "response")


def raise_api_error(status_code: int, data: bytes) -> NoReturn:
    try:
        root = load_object(data)
        error = object_value(root.get("error"), "error")
        code = string(error, "code")
        message = string(error, "message")
    except GeminiDecodingError:
        code = "http_error"
        message = f"Local Gemini API returned HTTP {status_code}"
    raise GeminiApiError(status_code, code, message)


def decode_health(root: JsonObject) -> Health:
    return Health(
        status=string(root, "status"),
        service=string(root, "service"),
        upstream=string(root, "upstream"),
        unofficial=boolean(root, "unofficial"),
        cookie_sync_configured=boolean(root, "cookie_sync_configured"),
    )


def decode_capabilities(value: object) -> ModelCapabilities:
    root = object_value(value, "capabilities")
    return ModelCapabilities(
        streaming=boolean(root, "streaming"),
        stateful_conversation=boolean(root, "stateful_conversation"),
        system_instruction=boolean(root, "system_instruction"),
        image_input=boolean(root, "image_input"),
        document_input=boolean(root, "document_input"),
        audio_input=boolean(root, "audio_input"),
        extended_thinking=boolean(root, "extended_thinking"),
        thinking_tiers=tuple(
            ThinkingTier(string_value(item, "thinking_tiers[]"))
            for item in array(root, "thinking_tiers")
        ),
        deep_research=boolean(root, "deep_research"),
        deep_research_account_dependent=boolean(
            root, "deep_research_account_dependent"
        ),
        thinking_levels=tuple(
            integer_value(item, "thinking_levels[]")
            for item in array(root, "thinking_levels")
        ),
    )


def decode_models(root: JsonObject) -> ModelList:
    return ModelList(
        tuple(
            Model(
                id=string(item_root, "id"),
                created=integer(item_root, "created"),
                owned_by=string(item_root, "owned_by"),
                capabilities=decode_capabilities(item_root.get("capabilities")),
            )
            for item_root in object_array(root, "data")
        )
    )


def decode_gemini_models(root: JsonObject) -> GeminiModelList:
    return GeminiModelList(
        tuple(
            GeminiModel(
                name=string(item_root, "name"),
                display_name=string(item_root, "displayName"),
                description=string(item_root, "description"),
                supported_generation_methods=tuple(
                    string_value(value, "supportedGenerationMethods[]")
                    for value in array(item_root, "supportedGenerationMethods")
                ),
                capabilities=decode_capabilities(item_root.get("capabilities")),
            )
            for item_root in object_array(root, "models")
        )
    )


def decode_file(root: JsonObject) -> FileResource:
    return FileResource(
        id=string(root, "id"),
        filename=string(root, "filename"),
        mime_type=string(root, "mime_type"),
        size=integer(root, "size"),
        status=FileStatus(string(root, "status")),
        created_at=integer(root, "created_at"),
        expires_at=integer(root, "expires_at"),
        reusable=boolean(root, "reusable"),
        failure_reason=optional_string(root, "failure_reason"),
        deleted=optional_boolean(root, "deleted", False),
    )


def decode_conversation(root: JsonObject) -> Conversation:
    return Conversation(
        id=string(root, "id"),
        model=string(root, "model"),
        thinking_level=integer(root, "thinking_level"),
        thinking_tier=ThinkingTier(string(root, "thinking_tier")),
        extended_thinking=boolean(root, "extended_thinking"),
        status=ConversationStatus(string(root, "status")),
        created_at=integer(root, "created_at"),
        updated_at=integer(root, "updated_at"),
        expires_at=integer(root, "expires_at"),
        turn_count=integer(root, "turn_count"),
        attachment_ids=tuple(
            string_value(item, "attachment_ids[]")
            for item in array(root, "attachment_ids")
        ),
        system_instruction_present=boolean(root, "system_instruction_present"),
        deleted=optional_boolean(root, "deleted", False),
    )


def decode_choice(root: JsonObject) -> MessageChoice:
    message = object_value(root.get("message"), "message")
    return MessageChoice(
        index=integer(root, "index"),
        message=AssistantMessage(
            role=MessageRole(string(message, "role")),
            content=string(message, "content"),
        ),
        finish_reason=string(root, "finish_reason"),
    )


def decode_conversation_message(root: JsonObject) -> ConversationMessage:
    return ConversationMessage(
        id=string(root, "id"),
        created=integer(root, "created"),
        conversation_id=string(root, "conversation_id"),
        model=string(root, "model"),
        choices=tuple(decode_choice(item) for item in object_array(root, "choices")),
        conversation=decode_conversation(
            object_value(root.get("conversation"), "conversation")
        ),
    )


def decode_research(root: JsonObject) -> Research:
    raw_plan = root.get("plan")
    plan = None
    if raw_plan is not None:
        plan_root = object_value(raw_plan, "plan")
        plan = ResearchPlan(
            title=optional_string(plan_root, "title"),
            query=optional_string(plan_root, "query"),
            steps=tuple(
                string_value(item, "steps[]") for item in array(plan_root, "steps")
            ),
            eta=optional_string(plan_root, "eta"),
            confirm_prompt=string(plan_root, "confirm_prompt"),
            modify_prompt=optional_string(plan_root, "modify_prompt"),
        )
    return Research(
        id=string(root, "id"),
        model=string(root, "model"),
        thinking_level=integer(root, "thinking_level"),
        thinking_tier=ThinkingTier(string(root, "thinking_tier")),
        extended_thinking=boolean(root, "extended_thinking"),
        status=ResearchStatus(string(root, "status")),
        prompt=string(root, "prompt"),
        sources=tuple(
            string_value(item, "sources[]") for item in array(root, "sources")
        ),
        plan=plan,
        notes=tuple(string_value(item, "notes[]") for item in array(root, "notes")),
        response_available=boolean(root, "response_available"),
        failure_reason=optional_string(root, "failure_reason"),
        created_at=integer(root, "created_at"),
        updated_at=integer(root, "updated_at"),
    )


def decode_research_response(root: JsonObject) -> ResearchResponse:
    response = object_value(root.get("response"), "response")
    return ResearchResponse(
        id=string(root, "id"),
        status=ResearchStatus(string(root, "status")),
        model=string(root, "model"),
        text=string(response, "text"),
    )


def decode_chat_completion(root: JsonObject) -> ChatCompletion:
    metadata = object_value(root.get("x_gemini_web"), "x_gemini_web")
    return ChatCompletion(
        id=string(root, "id"),
        created=integer(root, "created"),
        model=string(root, "model"),
        choices=tuple(decode_choice(item) for item in object_array(root, "choices")),
        web_metadata=WebMetadata(
            conversation_id=string(metadata, "conversation_id"),
            response_id=string(metadata, "response_id"),
            unofficial=boolean(metadata, "unofficial"),
        ),
    )


def decode_native_content(value: object) -> NativeContent:
    root = object_value(value, "content")
    return NativeContent(
        role=NativeContentRole(string(root, "role")),
        parts=tuple(
            TextPart(string(item, "text")) for item in object_array(root, "parts")
        ),
    )


def decode_generate_content(root: JsonObject) -> GenerateContentResponse:
    candidates: list[GenerateCandidate] = []
    for item in object_array(root, "candidates"):
        candidates.append(
            GenerateCandidate(
                content=decode_native_content(item.get("content")),
                index=integer(item, "index"),
                finish_reason=optional_string(item, "finishReason"),
            )
        )
    return GenerateContentResponse(
        candidates=tuple(candidates),
        model_version=string(root, "modelVersion"),
        unofficial=optional_boolean(root, "xGeminiWebUnofficial", False),
    )


def object_value(value: object, name: str) -> JsonObject:
    if not isinstance(value, dict) or any(not isinstance(key, str) for key in value):
        raise GeminiDecodingError(f"{name} must be an object")
    return value


def array(root: JsonObject, key: str) -> Sequence[object]:
    value = root.get(key)
    if not isinstance(value, list):
        raise GeminiDecodingError(f"{key} must be an array")
    return value


def object_array(root: JsonObject, key: str) -> tuple[JsonObject, ...]:
    return tuple(object_value(item, f"{key}[]") for item in array(root, key))


def string(root: JsonObject, key: str) -> str:
    return string_value(root.get(key), key)


def string_value(value: object, name: str) -> str:
    if not isinstance(value, str):
        raise GeminiDecodingError(f"{name} must be a string")
    return value


def optional_string(root: JsonObject, key: str) -> str | None:
    value = root.get(key)
    if value is None:
        return None
    return string_value(value, key)


def integer(root: JsonObject, key: str) -> int:
    return integer_value(root.get(key), key)


def integer_value(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise GeminiDecodingError(f"{name} must be an integer")
    return value


def boolean(root: JsonObject, key: str) -> bool:
    value = root.get(key)
    if not isinstance(value, bool):
        raise GeminiDecodingError(f"{key} must be a boolean")
    return value


def optional_boolean(root: JsonObject, key: str, default: bool) -> bool:
    value = root.get(key, default)
    if not isinstance(value, bool):
        raise GeminiDecodingError(f"{key} must be a boolean")
    return value
