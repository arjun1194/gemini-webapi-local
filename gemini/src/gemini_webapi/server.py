"""Dependency-free localhost HTTP API with OpenAI and Gemini-shaped routes."""

from __future__ import annotations

from collections.abc import Callable
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import os
import re
import socket
import threading
import time
import uuid
from urllib.parse import urlsplit

from .client import GeminiClient
from .config import Settings
from .cookie_sync import (
    parse_sync_payload,
    SYNC_HEADER,
    SYNC_HEADER_VALUE,
)
from .diagnostic_app import load_diagnostic_asset, TEST_APP_ROOT
from .errors import (
    FileTooLargeError,
    GeminiWebError,
    InvalidConversationStateError,
    ModelNotFoundError,
    PublicAPIError,
    UpstreamError,
)
from .model_sync import parse_model_sync_payload
from .models import (
    ConversationInfo,
    DEFAULT_MODEL,
    DEFAULT_RESEARCH_MODEL,
    FileResource,
    InputFile,
    InputImage,
    InputText,
    ModelCapabilities,
    ResearchInfo,
    StreamEvent,
    thinking_tier,
)
from .multipart import parse_file_upload


MAX_BODY_BYTES = 1_048_576
_NATIVE_GENERATE = re.compile(
    r"^/v1(?:beta)?/models/(?P<model>[^/:]+):(?P<method>generateContent|streamGenerateContent)$"
)
_FILE_RESOURCE = re.compile(r"^/v1/files/(?P<file_id>[^/]+)$")
_CONVERSATION_RESOURCE = re.compile(
    r"^/v1/conversations/(?P<conversation_id>[^/]+)$"
)
_CONVERSATION_MESSAGES = re.compile(
    r"^/v1/conversations/(?P<conversation_id>[^/]+)/messages$"
)
_RESEARCH_RESOURCE = re.compile(r"^/v1/research/(?P<research_id>[^/]+)$")
_RESEARCH_RESPONSE = re.compile(
    r"^/v1/research/(?P<research_id>[^/]+)/response$"
)
_IDEMPOTENCY_KEY = re.compile(r"^[A-Za-z0-9._:-]{1,128}$")


def render_chat_prompt(messages: object) -> str:
    if not isinstance(messages, list) or not messages:
        raise ValueError("messages must be a non-empty array")
    rendered: list[str] = []
    labels = {"system": "System", "user": "User", "assistant": "Assistant"}
    for message in messages:
        if not isinstance(message, dict):
            raise ValueError("each message must be an object")
        role = message.get("role")
        if role not in labels:
            raise ValueError(f"unsupported message role: {role!r}")
        text = _content_text(message.get("content"))
        rendered.append(f"{labels[role]}: {text}")
    if len(messages) == 1 and messages[0].get("role") == "user":
        return _content_text(messages[0].get("content"))
    rendered.append("Assistant:")
    return "\n\n".join(rendered)


def render_native_prompt(contents: object, system_instruction: object = None) -> str:
    if not isinstance(contents, list) or not contents:
        raise ValueError("contents must be a non-empty array")
    messages: list[dict[str, str]] = []
    if system_instruction is not None:
        if not isinstance(system_instruction, dict):
            raise ValueError("systemInstruction must be an object")
        messages.append(
            {"role": "system", "content": _parts_text(system_instruction.get("parts"))}
        )
    for content in contents:
        if not isinstance(content, dict):
            raise ValueError("each content must be an object")
        role = content.get("role", "user")
        mapped_role = "assistant" if role == "model" else role
        messages.append({"role": mapped_role, "content": _parts_text(content.get("parts"))})
    return render_chat_prompt(messages)


class GeminiAPIHandler(BaseHTTPRequestHandler):
    server_version = "GeminiWebLocal/0.2"
    protocol_version = "HTTP/1.1"

    @property
    def api_server(self) -> "GeminiAPIServer":
        return self.server  # type: ignore[return-value]

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        if path in {"/test", "/test-app"}:
            self._redirect(TEST_APP_ROOT)
            return
        diagnostic_asset = load_diagnostic_asset(path)
        if diagnostic_asset is not None:
            self._asset(diagnostic_asset.content, diagnostic_asset.content_type)
            return
        if path == "/health":
            self._json(
                HTTPStatus.OK,
                {
                    "status": "ok",
                    "service": "gemini-webapi-local",
                    "upstream": "not_probed",
                    "unofficial": True,
                    "cookie_sync_configured": bool(
                        self.api_server.settings.cookie_sync_token
                    ),
                },
            )
            return
        if path in {"/v1/models", "/v1beta/models"}:
            if not self._authorized():
                return
            models = self.api_server.client.list_model_specs()
            if path == "/v1/models":
                data = [
                    {
                        "id": model.id,
                        "object": "model",
                        "created": 0,
                        "owned_by": "gemini-web-unofficial",
                        "capabilities": _capabilities_dict(model.capabilities),
                    }
                    for model in models
                ]
                self._json(HTTPStatus.OK, {"object": "list", "data": data})
            else:
                self._json(
                    HTTPStatus.OK,
                    {
                        "models": [
                            {
                                "name": f"models/{model.id}",
                                "displayName": model.display_name,
                                "description": model.description,
                                "supportedGenerationMethods": [
                                    "generateContent",
                                    "streamGenerateContent",
                                ],
                                "capabilities": _capabilities_dict(
                                    model.capabilities
                                ),
                            }
                            for model in models
                        ]
                    },
                )
            return
        file_match = _FILE_RESOURCE.fullmatch(path)
        conversation_match = _CONVERSATION_RESOURCE.fullmatch(path)
        research_match = _RESEARCH_RESOURCE.fullmatch(path)
        research_response_match = _RESEARCH_RESPONSE.fullmatch(path)
        if file_match or conversation_match or research_match or research_response_match:
            if not self._authorized():
                return
            try:
                if file_match:
                    resource = self.api_server.client.get_file(
                        file_match.group("file_id")
                    )
                    self._json(HTTPStatus.OK, _file_dict(resource))
                elif conversation_match:
                    assert conversation_match is not None
                    info = self.api_server.client.get_conversation(
                        conversation_match.group("conversation_id")
                    )
                    self._json(HTTPStatus.OK, _conversation_dict(info))
                elif research_match:
                    assert research_match is not None
                    info = self.api_server.client.get_research(
                        research_match.group("research_id")
                    )
                    self._json(HTTPStatus.OK, _research_status_dict(info))
                else:
                    assert research_response_match is not None
                    info = self.api_server.client.get_research_response(
                        research_response_match.group("research_id")
                    )
                    self._json(HTTPStatus.OK, _research_response_dict(info))
            except PublicAPIError as exc:
                self._public_error(exc)
            except (BrokenPipeError, ConnectionResetError):
                return
            return
        self._error(HTTPStatus.NOT_FOUND, "route_not_found", "Route not found")

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        if path == "/internal/session/cookies":
            self._sync_cookies()
            return
        if path == "/internal/session/models":
            self._sync_models()
            return
        if not self._authorized():
            return
        try:
            if path == "/v1/files":
                self._upload_file()
                return
            body = self._read_json_body()
            if path == "/v1/conversations":
                self._create_conversation(body)
                return
            if path == "/v1/research":
                self._create_research(body)
                return
            message_match = _CONVERSATION_MESSAGES.fullmatch(path)
            if message_match:
                self._conversation_message(
                    body,
                    conversation_id=message_match.group("conversation_id"),
                )
                return
            if path == "/v1/chat/completions":
                self._chat_completions(body)
                return
            native = _NATIVE_GENERATE.fullmatch(path)
            if native:
                self._native_generate(
                    body,
                    model=native.group("model"),
                    stream=native.group("method") == "streamGenerateContent",
                )
                return
            self._error(HTTPStatus.NOT_FOUND, "route_not_found", "Route not found")
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, "invalid_request_error", str(exc))
        except ModelNotFoundError as exc:
            self._error(HTTPStatus.NOT_FOUND, "model_not_found", str(exc))
        except PublicAPIError as exc:
            self._public_error(exc)
        except UpstreamError as exc:
            status = HTTPStatus.BAD_GATEWAY
            if exc.status == 429:
                status = HTTPStatus.TOO_MANY_REQUESTS
            elif exc.status in {401, 403}:
                status = HTTPStatus.UNAUTHORIZED
            self._error(status, "upstream_error", str(exc))
        except GeminiWebError as exc:
            self._error(HTTPStatus.BAD_GATEWAY, "gemini_web_error", str(exc))
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception:
            self._error(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                "internal_error",
                "Unexpected local server error",
            )

    def do_PATCH(self) -> None:
        path = urlsplit(self.path).path
        if not self._authorized():
            return
        try:
            conversation_match = _CONVERSATION_RESOURCE.fullmatch(path)
            if not conversation_match:
                self._error(HTTPStatus.NOT_FOUND, "route_not_found", "Route not found")
                return
            self._update_conversation(
                self._read_json_body(),
                conversation_id=conversation_match.group("conversation_id"),
            )
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, "invalid_request_error", str(exc))
        except ModelNotFoundError as exc:
            self._error(HTTPStatus.NOT_FOUND, "model_not_found", str(exc))
        except PublicAPIError as exc:
            self._public_error(exc)
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception:
            self._error(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                "internal_error",
                "Unexpected local server error",
            )

    def do_DELETE(self) -> None:
        path = urlsplit(self.path).path
        if not self._authorized():
            return
        try:
            file_match = _FILE_RESOURCE.fullmatch(path)
            if file_match:
                resource = self.api_server.client.delete_file(
                    file_match.group("file_id")
                )
                body = _file_dict(resource)
                body["deleted"] = True
                self._json(HTTPStatus.OK, body)
                return
            conversation_match = _CONVERSATION_RESOURCE.fullmatch(path)
            if conversation_match:
                info = self.api_server.client.delete_conversation(
                    conversation_match.group("conversation_id")
                )
                body = _conversation_dict(info)
                body["deleted"] = True
                self._json(HTTPStatus.OK, body)
                return
            self._error(HTTPStatus.NOT_FOUND, "route_not_found", "Route not found")
        except PublicAPIError as exc:
            self._public_error(exc)
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception:
            self._error(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                "internal_error",
                "Unexpected local server error",
            )

    def _sync_cookies(self) -> None:
        if not self._cookie_sync_authorized():
            return
        try:
            material = parse_sync_payload(self._read_json_body())
            cookie_count = self.api_server.client.replace_cookies(material.header)
            self._json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "cookieCount": cookie_count,
                    "sessionValidation": "deferred_until_next_request",
                },
            )
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, "invalid_cookie_sync", str(exc))
        except GeminiWebError as exc:
            self._error(HTTPStatus.BAD_GATEWAY, "cookie_sync_error", str(exc))
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception:
            self._error(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                "internal_error",
                "Unexpected local server error",
            )

    def _sync_models(self) -> None:
        if not self._cookie_sync_authorized():
            return
        try:
            sync = parse_model_sync_payload(self._read_json_body())
            models = self.api_server.client.update_model_catalog(
                sync.models,
                complete=sync.complete,
            )
            self._json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "modelCount": len(models),
                    "catalog": "replaced" if sync.complete else "merged",
                },
            )
        except ValueError as exc:
            self._error(HTTPStatus.BAD_REQUEST, "invalid_model_sync", str(exc))
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception:
            self._error(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                "internal_error",
                "Unexpected local server error",
            )

    def _upload_file(self) -> None:
        body = self._read_body(
            max_bytes=self.api_server.settings.max_file_bytes + 131_072
        )
        upload = parse_file_upload(
            self.headers.get("Content-Type", ""),
            body,
            max_file_bytes=self.api_server.settings.max_file_bytes,
        )
        resource = self.api_server.client.upload_file(
            upload.data,
            filename=upload.filename,
            mime_type=upload.mime_type,
            reusable=upload.reusable,
        )
        self._json(HTTPStatus.CREATED, _file_dict(resource))

    def _create_conversation(self, body: object) -> None:
        if not isinstance(body, dict):
            raise ValueError("request body must be an object")
        model = body.get("model", DEFAULT_MODEL)
        extended_thinking = body.get("extended_thinking")
        thinking_level = body.get("thinking_level")
        system_instruction = body.get("system_instruction")
        if not isinstance(model, str):
            raise ValueError("model must be a string")
        if extended_thinking is not None and not isinstance(extended_thinking, bool):
            raise ValueError("extended_thinking must be a boolean")
        if thinking_level is not None and (
            isinstance(thinking_level, bool) or not isinstance(thinking_level, int)
        ):
            raise ValueError("thinking_level must be an integer from 0 through 4")
        if system_instruction is not None and not isinstance(system_instruction, str):
            raise ValueError("system_instruction must be a string")
        attachment_ids = _string_array(body.get("attachment_ids", []), "attachment_ids")
        conversation = self.api_server.client.create_conversation(
            model=model,
            extended_thinking=extended_thinking,
            thinking_level=thinking_level,
            system_instruction=system_instruction,
            attachment_ids=attachment_ids,
        )
        self._json(HTTPStatus.CREATED, _conversation_dict(conversation.info))

    def _update_conversation(self, body: object, *, conversation_id: str) -> None:
        if not isinstance(body, dict):
            raise ValueError("request body must be an object")
        allowed = {"model", "extended_thinking", "thinking_level"}
        unexpected = set(body) - allowed
        if unexpected:
            raise ValueError(
                "unsupported conversation update fields: "
                + ", ".join(sorted(unexpected))
            )
        model = body.get("model")
        extended_thinking = body.get("extended_thinking")
        thinking_level = body.get("thinking_level")
        if not isinstance(model, str) or not model.strip():
            raise ValueError("model must be a non-empty string")
        if extended_thinking is not None and not isinstance(extended_thinking, bool):
            raise ValueError("extended_thinking must be a boolean")
        if thinking_level is not None and (
            isinstance(thinking_level, bool) or not isinstance(thinking_level, int)
        ):
            raise ValueError("thinking_level must be an integer from 0 through 4")
        info = self.api_server.client.update_conversation_model(
            conversation_id,
            model=model,
            extended_thinking=extended_thinking,
            thinking_level=thinking_level,
        )
        self._json(HTTPStatus.OK, _conversation_dict(info))

    def _conversation_message(self, body: object, *, conversation_id: str) -> None:
        if not isinstance(body, dict):
            raise ValueError("request body must be an object")
        if (
            "model" in body
            or "thinking_level" in body
            or "extended_thinking" in body
        ):
            raise InvalidConversationStateError(
                "Change the conversation model before sending the next message"
            )
        content = _content_parts(body.get("content"))
        attachment_ids = _string_array(body.get("attachment_ids", []), "attachment_ids")
        stream = body.get("stream", False)
        if not isinstance(stream, bool):
            raise ValueError("stream must be a boolean")
        request_id = f"chatcmpl-{uuid.uuid4().hex}"
        created = int(time.time())
        if not stream:
            response = self.api_server.client.send_conversation(
                conversation_id,
                content,
                attachment_ids=attachment_ids,
            )
            info = self.api_server.client.get_conversation(conversation_id)
            self._json(
                HTTPStatus.OK,
                {
                    "id": request_id,
                    "object": "conversation.message",
                    "created": created,
                    "conversation_id": conversation_id,
                    "model": response.model,
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": response.text,
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": None,
                    "conversation": _conversation_dict(info),
                    "unofficial": True,
                },
            )
            return

        events = self.api_server.client.stream_conversation(
            conversation_id,
            content,
            attachment_ids=attachment_ids,
        )
        first = next(events)
        self._start_sse()
        try:
            self._send_openai_chunk(
                request_id,
                created,
                first.model,
                {"role": "assistant"},
                conversation_id=conversation_id,
            )
            self._send_conversation_event(
                first,
                request_id,
                created,
                conversation_id,
            )
            for event in events:
                self._send_conversation_event(
                    event,
                    request_id,
                    created,
                    conversation_id,
                )
            self._sse("[DONE]")
        except (BrokenPipeError, ConnectionResetError):
            raise
        except Exception:
            # Headers are already committed. Keep the stream error generic so
            # no upstream response, prompt, filename or secret can cross it.
            self._sse(
                json.dumps(
                    {
                        "error": {
                            "message": "Stateful stream ended before completion",
                            "type": "conversation_state_uncertain",
                            "code": "conversation_state_uncertain",
                        }
                    },
                    separators=(",", ":"),
                )
            )
            self._sse("[DONE]")
        finally:
            close = getattr(events, "close", None)
            if close:
                close()
            self.close_connection = True

    def _create_research(self, body: object) -> None:
        if not isinstance(body, dict):
            raise ValueError("request body must be an object")
        prompt = body.get("prompt")
        model = body.get("model", DEFAULT_RESEARCH_MODEL)
        extended_thinking = body.get("extended_thinking")
        thinking_level = body.get("thinking_level")
        sources = body.get("sources", ["google_search"])
        idempotency_key = self.headers.get("Idempotency-Key")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string")
        if not isinstance(model, str):
            raise ValueError("model must be a string")
        if extended_thinking is not None and not isinstance(extended_thinking, bool):
            raise ValueError("extended_thinking must be a boolean")
        if thinking_level is not None and (
            isinstance(thinking_level, bool) or not isinstance(thinking_level, int)
        ):
            raise ValueError("thinking_level must be an integer from 0 through 4")
        if not idempotency_key or not _IDEMPOTENCY_KEY.fullmatch(idempotency_key):
            raise ValueError(
                "Idempotency-Key header is required and must contain 1-128 letters, digits, '.', '_', ':', or '-'"
            )
        if sources != ["google_search"]:
            raise ValueError(
                "sources currently supports only ['google_search']; Drive, Gmail and NotebookLM are not implemented"
            )
        info = self.api_server.client.register_research(
            prompt,
            model=model,
            extended_thinking=extended_thinking,
            thinking_level=thinking_level,
            idempotency_key=idempotency_key,
        )
        self._json(HTTPStatus.ACCEPTED, _research_status_dict(info))

    def _chat_completions(self, body: object) -> None:
        if not isinstance(body, dict):
            raise ValueError("request body must be an object")
        model = body.get("model", DEFAULT_MODEL)
        if not isinstance(model, str):
            raise ValueError("model must be a string")
        prompt = render_chat_prompt(body.get("messages"))
        extended_thinking, thinking_level = _thinking_options(body)
        stream = body.get("stream", False)
        if not isinstance(stream, bool):
            raise ValueError("stream must be a boolean")
        request_id = f"chatcmpl-{uuid.uuid4().hex}"
        created = int(time.time())
        if stream:
            events = self.api_server.client.stream(
                prompt,
                model=model,
                extended_thinking=extended_thinking,
                thinking_level=thinking_level,
            )
            first = next(events)
            self._start_sse()
            try:
                self._send_openai_chunk(
                    request_id, created, first.model, {"role": "assistant"}
                )
                self._send_openai_event(first, request_id, created, model)
                for event in events:
                    self._send_openai_event(event, request_id, created, model)
                self._sse("[DONE]")
            finally:
                close = getattr(events, "close", None)
                if close:
                    close()
                self.close_connection = True
            return

        response = self.api_server.client.generate(
            prompt,
            model=model,
            extended_thinking=extended_thinking,
            thinking_level=thinking_level,
        )
        self._json(
            HTTPStatus.OK,
            {
                "id": request_id,
                "object": "chat.completion",
                "created": created,
                "model": response.model,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": response.text},
                        "finish_reason": "stop",
                    }
                ],
                "usage": None,
                "x_gemini_web": {
                    "conversation_id": response.state.conversation_id,
                    "response_id": response.state.response_id,
                    "unofficial": True,
                },
            },
        )

    def _native_generate(self, body: object, *, model: str, stream: bool) -> None:
        if not isinstance(body, dict):
            raise ValueError("request body must be an object")
        prompt = render_native_prompt(body.get("contents"), body.get("systemInstruction"))
        extended_thinking, thinking_level = _thinking_options(body, native=True)
        if stream:
            events = self.api_server.client.stream(
                prompt,
                model=model,
                extended_thinking=extended_thinking,
                thinking_level=thinking_level,
            )
            first = next(events)
            self._start_sse()
            try:
                self._send_native_event(first)
                for event in events:
                    self._send_native_event(event)
            finally:
                close = getattr(events, "close", None)
                if close:
                    close()
                self.close_connection = True
            return
        response = self.api_server.client.generate(
            prompt,
            model=model,
            extended_thinking=extended_thinking,
            thinking_level=thinking_level,
        )
        self._json(
            HTTPStatus.OK,
            {
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [{"text": response.text}],
                        },
                        "finishReason": "STOP",
                        "index": 0,
                    }
                ],
                "modelVersion": response.model,
                "xGeminiWebUnofficial": True,
            },
        )

    def _send_openai_event(
        self,
        event: StreamEvent,
        request_id: str,
        created: int,
        requested_model: str,
    ) -> None:
        if event.done:
            self._send_openai_chunk(
                request_id, created, event.model, {}, finish_reason="stop"
            )
        elif event.delta:
            self._send_openai_chunk(
                request_id, created, event.model or requested_model, {"content": event.delta}
            )

    def _send_conversation_event(
        self,
        event: StreamEvent,
        request_id: str,
        created: int,
        conversation_id: str,
    ) -> None:
        if event.done:
            info = self.api_server.client.get_conversation(conversation_id)
            self._send_openai_chunk(
                request_id,
                created,
                event.model,
                {},
                finish_reason="stop",
                conversation_id=conversation_id,
                conversation=_conversation_dict(info),
            )
        elif event.delta:
            self._send_openai_chunk(
                request_id,
                created,
                event.model,
                {"content": event.delta},
                conversation_id=conversation_id,
            )

    def _send_openai_chunk(
        self,
        request_id: str,
        created: int,
        model: str,
        delta: dict[str, str],
        *,
        finish_reason: str | None = None,
        conversation_id: str | None = None,
        conversation: dict[str, object] | None = None,
    ) -> None:
        chunk: dict[str, object] = {
            "id": request_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model,
            "choices": [
                {
                    "index": 0,
                    "delta": delta,
                    "finish_reason": finish_reason,
                }
            ],
        }
        if conversation_id is not None:
            chunk["conversation_id"] = conversation_id
        if conversation is not None:
            chunk["conversation"] = conversation
        self._sse(
            json.dumps(
                chunk,
                separators=(",", ":"),
            )
        )

    def _send_native_event(self, event: StreamEvent) -> None:
        if not event.delta:
            return
        self._sse(
            json.dumps(
                {
                    "candidates": [
                        {
                            "content": {
                                "role": "model",
                                "parts": [{"text": event.delta}],
                            },
                            "index": 0,
                        }
                    ],
                    "modelVersion": event.model,
                },
                separators=(",", ":"),
            )
        )

    def _authorized(self) -> bool:
        expected = self.api_server.settings.local_api_key
        if not expected:
            return True
        authorization = self.headers.get("Authorization", "")
        bearer = authorization[7:] if authorization.startswith("Bearer ") else ""
        alternate = self.headers.get("x-api-key", "")
        if hmac.compare_digest(bearer, expected) or hmac.compare_digest(alternate, expected):
            return True
        self.close_connection = True
        self._error(HTTPStatus.UNAUTHORIZED, "invalid_api_key", "Invalid local API key")
        return False

    def _cookie_sync_authorized(self) -> bool:
        expected = self.api_server.settings.cookie_sync_token
        marker = self.headers.get(SYNC_HEADER, "")
        authorization = self.headers.get("Authorization", "")
        bearer = authorization[7:] if authorization.startswith("Bearer ") else ""
        if (
            expected
            and hmac.compare_digest(marker, SYNC_HEADER_VALUE)
            and hmac.compare_digest(bearer, expected)
        ):
            return True
        self.close_connection = True
        self._error(
            HTTPStatus.UNAUTHORIZED,
            "invalid_cookie_sync_token",
            "Cookie synchronization is not configured or authorized",
        )
        return False

    def _read_json_body(self) -> object:
        raw = self._read_body(max_bytes=MAX_BODY_BYTES)
        try:
            return json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError("request body is not valid UTF-8 JSON") from exc

    def _read_body(self, *, max_bytes: int) -> bytes:
        raw_length = self.headers.get("Content-Length")
        if not raw_length:
            raise ValueError("Content-Length is required")
        try:
            length = int(raw_length)
        except ValueError as exc:
            raise ValueError("Content-Length is invalid") from exc
        if length <= 0:
            raise ValueError("request body must not be empty")
        if length > max_bytes:
            raise FileTooLargeError("Request body exceeds the configured limit")
        return self.rfile.read(length)

    def _start_sse(self) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Connection", "close")
        self.end_headers()

    def _sse(self, payload: str) -> None:
        self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
        self.wfile.flush()

    def _json(self, status: HTTPStatus, body: object) -> None:
        encoded = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(encoded)

    def _asset(self, content: bytes, content_type: str) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; connect-src 'self'; img-src 'self' data:; "
            "script-src 'self'; style-src 'self'; base-uri 'none'; "
            "form-action 'none'; frame-ancestors 'none'",
        )
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(content)

    def _redirect(self, location: str) -> None:
        self.send_response(HTTPStatus.FOUND)
        self.send_header("Location", location)
        self.send_header("Content-Length", "0")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

    def _error(self, status: HTTPStatus, kind: str, message: str) -> None:
        self._json(
            status,
            {
                "error": {
                    "message": message,
                    "type": kind,
                    "code": kind,
                }
            },
        )

    def _public_error(self, error: PublicAPIError) -> None:
        self._error(HTTPStatus(error.status), error.code, str(error))

    def log_message(self, format: str, *args: object) -> None:
        # Log method/path/status only. Headers, bodies, prompts and cookies never
        # enter the request log.
        status = args[1] if len(args) > 1 else "-"
        print(
            f"[{self.log_date_time_string()}] "
            f"{self.command} {urlsplit(self.path).path} {status}"
        )


class GeminiAPIServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, settings: Settings, client: GeminiClient | None = None) -> None:
        self.settings = settings
        self.client = client or GeminiClient(settings)
        address = (settings.host, settings.port)
        if settings.host == "::1":
            self.address_family = socket.AF_INET6
        super().__init__(address, GeminiAPIHandler)


def _parent_is_alive(parent_pid: int) -> bool:
    try:
        os.kill(parent_pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _shutdown_when_parent_exits(
    server: GeminiAPIServer,
    parent_pid: int,
    *,
    check_interval: float = 0.5,
    is_alive: Callable[[int], bool] = _parent_is_alive,
) -> None:
    while True:
        time.sleep(check_interval)
        if not is_alive(parent_pid):
            server.shutdown()
            return


def serve(settings: Settings | None = None, *, parent_pid: int | None = None) -> None:
    settings = settings or Settings.from_env()
    server = GeminiAPIServer(settings)
    print(
        f"Unofficial Gemini Web API listening on http://{settings.host}:{settings.port} "
        "(personal/local use only)"
    )
    if parent_pid is not None:
        threading.Thread(
            target=_shutdown_when_parent_exits,
            args=(server, parent_pid),
            name="gemini-parent-monitor",
            daemon=True,
        ).start()
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def _content_text(content: object) -> str:
    if isinstance(content, str):
        if not content.strip():
            raise ValueError("message content must not be empty")
        return content
    if isinstance(content, list):
        texts: list[str] = []
        for part in content:
            if not isinstance(part, dict) or part.get("type") not in {"text", "input_text"}:
                raise ValueError("only text message content is currently supported")
            text = part.get("text")
            if not isinstance(text, str):
                raise ValueError("text content part must contain a string")
            texts.append(text)
        joined = "\n".join(texts)
        if not joined.strip():
            raise ValueError("message content must not be empty")
        return joined
    raise ValueError("message content must be text")


def _parts_text(parts: object) -> str:
    if not isinstance(parts, list) or not parts:
        raise ValueError("parts must be a non-empty array")
    texts: list[str] = []
    for part in parts:
        if not isinstance(part, dict) or not isinstance(part.get("text"), str):
            raise ValueError("only text parts are currently supported")
        texts.append(part["text"])
    return "\n".join(texts)


def _content_parts(value: object) -> list[InputText | InputImage | InputFile]:
    if isinstance(value, str):
        if not value.strip():
            raise ValueError("content must not be empty")
        return [InputText(value)]
    if not isinstance(value, list) or not value:
        raise ValueError("content must be a non-empty array")
    parts: list[InputText | InputImage | InputFile] = []
    for part in value:
        if not isinstance(part, dict):
            raise ValueError("each content part must be an object")
        part_type = part.get("type")
        if part_type == "input_text":
            text = part.get("text")
            if not isinstance(text, str) or not text.strip():
                raise ValueError("input_text must contain non-empty text")
            parts.append(InputText(text))
        elif part_type in {"input_image", "input_file"}:
            file_id = part.get("file_id")
            if not isinstance(file_id, str) or not file_id:
                raise ValueError(f"{part_type} must contain a file_id")
            parts.append(
                InputImage(file_id) if part_type == "input_image" else InputFile(file_id)
            )
        else:
            raise ValueError("unsupported conversation content part type")
    return parts


def _string_array(value: object, name: str) -> list[str]:
    if not isinstance(value, list) or any(
        not isinstance(item, str) or not item for item in value
    ):
        raise ValueError(f"{name} must be an array of non-empty strings")
    return value


def _capabilities_dict(capabilities: ModelCapabilities) -> dict[str, object]:
    return {
        "streaming": capabilities.streaming,
        "stateful_conversation": capabilities.stateful_conversation,
        "system_instruction": capabilities.system_instruction,
        "image_input": capabilities.image_input,
        "document_input": capabilities.document_input,
        "audio_input": capabilities.audio_input,
        "extended_thinking": capabilities.extended_thinking,
        "thinking_tiers": list(capabilities.thinking_tiers),
        "deep_research": capabilities.deep_research,
        "deep_research_account_dependent": (
            capabilities.deep_research_account_dependent
        ),
        "thinking_levels": list(capabilities.thinking_levels),
    }


def _file_dict(resource: FileResource) -> dict[str, object]:
    return {
        "id": resource.id,
        "object": "file",
        "filename": resource.filename,
        "mime_type": resource.mime_type,
        "size": resource.size,
        "status": resource.status.value,
        "created_at": resource.created_at,
        "expires_at": resource.expires_at,
        "reusable": resource.reusable,
        "failure_reason": resource.failure_reason,
        "unofficial": True,
    }


def _conversation_dict(info: ConversationInfo) -> dict[str, object]:
    return {
        "id": info.id,
        "object": "conversation",
        "model": info.model,
        "thinking_level": info.thinking_level,
        "thinking_tier": thinking_tier(info.thinking_level),
        "extended_thinking": info.thinking_level == 0,
        "status": info.status.value,
        "created_at": info.created_at,
        "updated_at": info.updated_at,
        "expires_at": info.expires_at,
        "turn_count": info.turn_count,
        "attachment_ids": list(info.attachment_ids),
        "system_instruction_present": info.system_instruction_present,
        "unofficial": True,
    }


def _research_status_dict(info: ResearchInfo) -> dict[str, object]:
    plan = info.plan
    return {
        "id": info.id,
        "object": "research",
        "model": info.model,
        "thinking_level": info.thinking_level,
        "thinking_tier": thinking_tier(info.thinking_level),
        "extended_thinking": info.thinking_level == 0,
        "status": info.status.value,
        "prompt": info.prompt,
        "sources": ["google_search"],
        "plan": (
            {
                "title": plan.title,
                "query": plan.query,
                "steps": list(plan.steps),
                "eta": plan.eta_text,
                "confirm_prompt": plan.confirm_prompt,
                "modify_prompt": plan.modify_prompt,
            }
            if plan is not None
            else None
        ),
        "notes": list(info.notes),
        "response_available": (
            info.status.value == "completed"
        ),
        "failure_reason": info.failure_reason,
        "created_at": info.created_at,
        "updated_at": info.updated_at,
        "unofficial": True,
    }


def _research_response_dict(info: ResearchInfo) -> dict[str, object]:
    return {
        "id": info.id,
        "object": "research.response",
        "status": info.status.value,
        "model": info.model,
        "response": {"text": info.result_text},
        "unofficial": True,
    }


def _thinking_options(
    body: dict[str, object], *, native: bool = False
) -> tuple[bool | None, int | None]:
    extended_key = "extendedThinking" if native else "extended_thinking"
    extended = body.get(extended_key)
    level = body.get("thinking_level")
    if native:
        generation_config = body.get("generationConfig")
        if generation_config is not None:
            if not isinstance(generation_config, dict):
                raise ValueError("generationConfig must be an object")
            if extended is None:
                extended = generation_config.get("extendedThinking")
            if level is None:
                level = generation_config.get("thinkingLevel")
    if extended is not None and not isinstance(extended, bool):
        raise ValueError(f"{extended_key} must be a boolean")
    if level is not None and (
        isinstance(level, bool) or not isinstance(level, int)
    ):
        raise ValueError("thinking_level must be an integer from 0 through 4")
    return extended, level
