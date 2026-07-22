"""High-level type-safe client for every public localhost API workflow."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
import json
import mimetypes
from pathlib import Path
import secrets
from urllib.parse import quote

from . import _wire
from .errors import GeminiDecodingError
from .models import (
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
    InputFile,
    InputImage,
    InputText,
    ModelList,
    Research,
    ResearchResponse,
    SendMessageRequest,
    StreamEvent,
    UploadFile,
)
from .transport import HttpRequest, HttpResponse, HttpTransport, UrlLibHttpTransport


class GeminiApiClient:
    """Blocking client with explicit, injectable networking and no retries."""

    def __init__(
        self,
        *,
        base_url: str = "http://127.0.0.1:8787",
        api_key: str | None = None,
        transport: HttpTransport | None = None,
    ) -> None:
        normalized = base_url.rstrip("/")
        if not normalized:
            raise ValueError("base_url must not be empty")
        self._base_url = normalized
        self._api_key = api_key
        self._transport = transport or UrlLibHttpTransport()

    def health(self) -> Health:
        return _wire.decode_health(self._get_json("/health"))

    def list_models(self) -> ModelList:
        return _wire.decode_models(self._get_json("/v1/models"))

    def list_gemini_models(self) -> GeminiModelList:
        return _wire.decode_gemini_models(self._get_json("/v1beta/models"))

    def upload_file(self, upload: UploadFile) -> FileResource:
        path = Path(upload.path)
        data = path.read_bytes()
        filename = path.name
        if not filename:
            raise ValueError("upload path must have a filename")
        mime_type = upload.mime_type or mimetypes.guess_type(filename)[0]
        if not mime_type:
            raise ValueError("mime_type is required when it cannot be inferred")
        boundary = f"gemini-local-{secrets.token_hex(16)}"
        body = _multipart_body(
            boundary,
            filename=filename,
            mime_type=mime_type,
            data=data,
            reusable=upload.reusable,
        )
        root = self._request_json(
            "POST",
            "/v1/files",
            body=body,
            extra_headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        return _wire.decode_file(root)

    def get_file(self, file_id: str) -> FileResource:
        return _wire.decode_file(self._get_json(f"/v1/files/{_id(file_id)}"))

    def delete_file(self, file_id: str) -> FileResource:
        return _wire.decode_file(
            self._request_json("DELETE", f"/v1/files/{_id(file_id)}")
        )

    def create_conversation(self, request: CreateConversationRequest) -> Conversation:
        body: dict[str, object] = {
            "model": request.model,
            "attachment_ids": list(request.attachment_ids),
        }
        _put_optional(body, "extended_thinking", request.extended_thinking)
        _put_optional(body, "system_instruction", request.system_instruction)
        return _wire.decode_conversation(
            self._post_json("/v1/conversations", body)
        )

    def get_conversation(self, conversation_id: str) -> Conversation:
        return _wire.decode_conversation(
            self._get_json(f"/v1/conversations/{_id(conversation_id)}")
        )

    def delete_conversation(self, conversation_id: str) -> Conversation:
        return _wire.decode_conversation(
            self._request_json(
                "DELETE", f"/v1/conversations/{_id(conversation_id)}"
            )
        )

    def send_message(
        self, conversation_id: str, request: SendMessageRequest
    ) -> ConversationMessage:
        root = self._post_json(
            f"/v1/conversations/{_id(conversation_id)}/messages",
            _message_body(request, stream=False),
        )
        return _wire.decode_conversation_message(root)

    def stream_message(
        self, conversation_id: str, request: SendMessageRequest
    ) -> Iterator[StreamEvent]:
        return self._stream_openai(
            f"/v1/conversations/{_id(conversation_id)}/messages",
            _message_body(request, stream=True),
        )

    def create_research(
        self, request: CreateResearchRequest, *, idempotency_key: str
    ) -> Research:
        if not idempotency_key:
            raise ValueError("idempotency_key must not be empty")
        root = self._post_json(
            "/v1/research",
            {
                "prompt": request.prompt,
                "model": request.model,
                "extended_thinking": request.extended_thinking,
                "sources": list(request.sources),
            },
            extra_headers={"Idempotency-Key": idempotency_key},
        )
        return _wire.decode_research(root)

    def get_research(self, research_id: str) -> Research:
        return _wire.decode_research(
            self._get_json(f"/v1/research/{_id(research_id)}")
        )

    def get_research_response(self, research_id: str) -> ResearchResponse:
        return _wire.decode_research_response(
            self._get_json(f"/v1/research/{_id(research_id)}/response")
        )

    def create_chat_completion(
        self, request: CreateChatCompletionRequest
    ) -> ChatCompletion:
        body: dict[str, object] = {
            "model": request.model,
            "messages": [
                {"role": message.role.value, "content": message.content}
                for message in request.messages
            ],
            "stream": False,
        }
        _put_optional(body, "extended_thinking", request.extended_thinking)
        return _wire.decode_chat_completion(
            self._post_json("/v1/chat/completions", body)
        )

    def stream_chat_completion(
        self, request: CreateChatCompletionRequest
    ) -> Iterator[StreamEvent]:
        body: dict[str, object] = {
            "model": request.model,
            "messages": [
                {"role": message.role.value, "content": message.content}
                for message in request.messages
            ],
            "stream": True,
        }
        _put_optional(body, "extended_thinking", request.extended_thinking)
        return self._stream_openai("/v1/chat/completions", body)

    def generate_content(
        self, model: str, request: GenerateContentRequest
    ) -> GenerateContentResponse:
        root = self._post_json(
            f"/v1beta/models/{_id(model)}:generateContent",
            _generate_body(request),
        )
        return _wire.decode_generate_content(root)

    def stream_generate_content(
        self, model: str, request: GenerateContentRequest
    ) -> Iterator[StreamEvent]:
        stream = self._open_stream(
            f"/v1beta/models/{_id(model)}:streamGenerateContent",
            _generate_body(request),
        )

        def events() -> Iterator[StreamEvent]:
            for data in stream:
                try:
                    root = _wire.object_value(json.loads(data), "stream event")
                except json.JSONDecodeError as error:
                    raise GeminiDecodingError("Malformed native SSE JSON event") from error
                response = _wire.decode_generate_content(root)
                delta = "".join(
                    part.text
                    for candidate in response.candidates
                    for part in candidate.content.parts
                )
                yield StreamEvent(delta, response.model_version, False)

        return events()

    def _stream_openai(
        self, path: str, body: Mapping[str, object]
    ) -> Iterator[StreamEvent]:
        stream = self._open_stream(path, body)

        def events() -> Iterator[StreamEvent]:
            for data in stream:
                if data == "[DONE]":
                    return
                try:
                    root = _wire.object_value(json.loads(data), "stream event")
                except (json.JSONDecodeError, UnicodeDecodeError) as error:
                    raise GeminiDecodingError("Malformed SSE JSON event") from error
                if "error" in root:
                    _wire.raise_api_error(200, json.dumps(root).encode())
                choices = _wire.object_array(root, "choices")
                if len(choices) != 1:
                    raise GeminiDecodingError("stream choices must contain one item")
                choice = choices[0]
                delta_root = _wire.object_value(choice.get("delta"), "delta")
                delta = _wire.optional_string(delta_root, "content") or ""
                finish_reason = _wire.optional_string(choice, "finish_reason")
                conversation = None
                if root.get("conversation") is not None:
                    conversation = _wire.decode_conversation(
                        _wire.object_value(root.get("conversation"), "conversation")
                    )
                yield StreamEvent(
                    delta=delta,
                    model=_wire.string(root, "model"),
                    done=finish_reason == "stop",
                    conversation_id=_wire.optional_string(root, "conversation_id"),
                    conversation=conversation,
                )

        return events()

    def _open_stream(
        self, path: str, body: Mapping[str, object]
    ) -> Iterator[str]:
        response = self._transport.stream(
            HttpRequest(
                method="POST",
                url=self._url(path),
                headers=self._headers({"Content-Type": "application/json"}),
                body=json.dumps(body, separators=(",", ":")).encode(),
            )
        )
        if not 200 <= response.status_code < 300:
            _wire.raise_api_error(response.status_code, response.error_body)
        return response.events

    def _get_json(self, path: str) -> _wire.JsonObject:
        return self._request_json("GET", path)

    def _post_json(
        self,
        path: str,
        body: Mapping[str, object],
        *,
        extra_headers: Mapping[str, str] | None = None,
    ) -> _wire.JsonObject:
        headers = {"Content-Type": "application/json"}
        if extra_headers:
            headers.update(extra_headers)
        return self._request_json(
            "POST",
            path,
            body=json.dumps(body, separators=(",", ":")).encode(),
            extra_headers=headers,
        )

    def _request_json(
        self,
        method: str,
        path: str,
        *,
        body: bytes | None = None,
        extra_headers: Mapping[str, str] | None = None,
    ) -> _wire.JsonObject:
        response: HttpResponse = self._transport.send(
            HttpRequest(
                method=method,
                url=self._url(path),
                headers=self._headers(extra_headers),
                body=body,
            )
        )
        if not 200 <= response.status_code < 300:
            _wire.raise_api_error(response.status_code, response.body)
        return _wire.load_object(response.body)

    def _headers(
        self, extra_headers: Mapping[str, str] | None = None
    ) -> dict[str, str]:
        headers = {"Accept": "application/json, text/event-stream"}
        if self._api_key is not None:
            headers["Authorization"] = f"Bearer {self._api_key}"
        if extra_headers:
            headers.update(extra_headers)
        return headers

    def _url(self, path: str) -> str:
        return f"{self._base_url}{path}"


def _id(value: str) -> str:
    if not value:
        raise ValueError("resource identifier must not be empty")
    return quote(value, safe="")


def _put_optional(target: dict[str, object], key: str, value: object | None) -> None:
    if value is not None:
        target[key] = value


def _message_body(request: SendMessageRequest, *, stream: bool) -> dict[str, object]:
    content: list[dict[str, str]] = []
    for part in request.content:
        if isinstance(part, InputText):
            content.append({"type": "input_text", "text": part.text})
        elif isinstance(part, InputImage):
            content.append({"type": "input_image", "file_id": part.file_id})
        elif isinstance(part, InputFile):
            content.append({"type": "input_file", "file_id": part.file_id})
        else:
            raise TypeError(f"Unsupported content part: {type(part).__name__}")
    return {
        "content": content,
        "attachment_ids": list(request.attachment_ids),
        "stream": stream,
    }


def _generate_body(request: GenerateContentRequest) -> dict[str, object]:
    body: dict[str, object] = {
        "contents": [
            {
                "role": content.role.value,
                "parts": [{"text": part.text} for part in content.parts],
            }
            for content in request.contents
        ]
    }
    if request.system_instruction:
        body["systemInstruction"] = {
            "parts": [{"text": part.text} for part in request.system_instruction]
        }
    if request.extended_thinking is not None:
        body["generationConfig"] = {
            "extendedThinking": request.extended_thinking
        }
    return body


def _multipart_body(
    boundary: str,
    *,
    filename: str,
    mime_type: str,
    data: bytes,
    reusable: bool,
) -> bytes:
    marker = f"--{boundary}\r\n".encode()
    return b"".join(
        (
            marker,
            b'Content-Disposition: form-data; name="reusable"\r\n\r\n',
            (b"true" if reusable else b"false"),
            b"\r\n",
            marker,
            (
                'Content-Disposition: form-data; name="file"; filename="'
                + filename.replace('"', "")
                + '"\r\n'
            ).encode(),
            f"Content-Type: {mime_type}\r\n\r\n".encode(),
            data,
            b"\r\n",
            f"--{boundary}--\r\n".encode(),
        )
    )
