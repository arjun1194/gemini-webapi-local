from __future__ import annotations

from collections.abc import Iterator
import json
from pathlib import Path
import tempfile
import unittest

from gemini_local_api import (
    ChatMessage,
    CreateChatCompletionRequest,
    CreateConversationRequest,
    GeminiApiClient,
    GeminiApiError,
    InputText,
    MessageRole,
    SendMessageRequest,
    UploadFile,
)
from gemini_local_api.transport import (
    HttpRequest,
    HttpResponse,
    StreamResponse,
)


CAPABILITIES = {
    "streaming": True,
    "stateful_conversation": True,
    "system_instruction": True,
    "image_input": True,
    "document_input": True,
    "audio_input": True,
    "extended_thinking": True,
    "thinking_tiers": ["low", "high"],
    "deep_research": False,
    "deep_research_account_dependent": True,
    "thinking_levels": [0, 1, 2, 3, 4],
}

CONVERSATION = {
    "id": "conv_1",
    "object": "conversation",
    "model": "gemini-3.5-flash",
    "thinking_level": 4,
    "thinking_tier": "low",
    "extended_thinking": False,
    "status": "ready",
    "created_at": 10,
    "updated_at": 11,
    "expires_at": 12,
    "turn_count": 1,
    "attachment_ids": [],
    "system_instruction_present": False,
    "unofficial": True,
}


class FakeTransport:
    def __init__(self) -> None:
        self.requests: list[HttpRequest] = []
        self.response = HttpResponse(200, b"{}")
        self.stream_response = StreamResponse(200, iter(()))

    def send(self, request: HttpRequest) -> HttpResponse:
        self.requests.append(request)
        return self.response

    def stream(self, request: HttpRequest) -> StreamResponse:
        self.requests.append(request)
        return self.stream_response


class GeminiApiClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.transport = FakeTransport()
        self.client = GeminiApiClient(api_key="secret", transport=self.transport)

    def respond(self, value: object, *, status: int = 200) -> None:
        self.transport.response = HttpResponse(status, json.dumps(value).encode())

    def test_models_are_decoded_into_owned_types(self) -> None:
        self.respond(
            {
                "object": "list",
                "data": [
                    {
                        "id": "gemini-3.5-flash",
                        "object": "model",
                        "created": 0,
                        "owned_by": "gemini-web-unofficial",
                        "capabilities": CAPABILITIES,
                    }
                ],
            }
        )

        models = self.client.list_models()

        self.assertEqual("gemini-3.5-flash", models.data[0].id)
        self.assertTrue(models.data[0].capabilities.audio_input)
        self.assertEqual((0, 1, 2, 3, 4), models.data[0].capabilities.thinking_levels)
        self.assertEqual("Bearer secret", self.transport.requests[0].headers["Authorization"])

    def test_conversation_request_uses_wire_names_only_at_boundary(self) -> None:
        self.respond(CONVERSATION, status=201)

        conversation = self.client.create_conversation(
            CreateConversationRequest(extended_thinking=False)
        )

        body = json.loads(self.transport.requests[0].body or b"{}")
        self.assertEqual(False, body["extended_thinking"])
        self.assertNotIn("system_instruction", body)
        self.assertEqual("conv_1", conversation.id)

    def test_stream_is_projected_to_owned_events(self) -> None:
        chunks = [
            json.dumps(
                {
                    "id": "chatcmpl-1",
                    "object": "chat.completion.chunk",
                    "created": 1,
                    "model": "gemini-3.5-flash",
                    "choices": [
                        {"index": 0, "delta": {"content": "Hi"}, "finish_reason": None}
                    ],
                    "conversation_id": "conv_1",
                }
            ),
            json.dumps(
                {
                    "id": "chatcmpl-1",
                    "object": "chat.completion.chunk",
                    "created": 1,
                    "model": "gemini-3.5-flash",
                    "choices": [
                        {"index": 0, "delta": {}, "finish_reason": "stop"}
                    ],
                    "conversation_id": "conv_1",
                    "conversation": CONVERSATION,
                }
            ),
            "[DONE]",
        ]
        self.transport.stream_response = StreamResponse(200, iter(chunks))

        events = list(
            self.client.stream_message(
                "conv_1", SendMessageRequest(content=(InputText("Hello"),))
            )
        )

        self.assertEqual("Hi", events[0].delta)
        self.assertTrue(events[1].done)
        self.assertEqual("ready", events[1].conversation.status)

    def test_chat_completion_decodes_metadata(self) -> None:
        self.respond(
            {
                "id": "chatcmpl-1",
                "object": "chat.completion",
                "created": 1,
                "model": "gemini-3.5-flash",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "Hello"},
                        "finish_reason": "stop",
                    }
                ],
                "usage": None,
                "x_gemini_web": {
                    "conversation_id": "upstream-conversation",
                    "response_id": "upstream-response",
                    "unofficial": True,
                },
            }
        )

        response = self.client.create_chat_completion(
            CreateChatCompletionRequest(
                messages=(ChatMessage(MessageRole.USER, "Hello"),)
            )
        )

        self.assertEqual("Hello", response.choices[0].message.content)
        self.assertTrue(response.web_metadata.unofficial)

    def test_upload_is_multipart_and_typed(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, "note.txt")
            path.write_text("hello", encoding="utf-8")
            self.respond(
                {
                    "id": "file_1",
                    "object": "file",
                    "filename": "note.txt",
                    "mime_type": "text/plain",
                    "size": 5,
                    "status": "ready",
                    "created_at": 1,
                    "expires_at": 2,
                    "reusable": False,
                    "failure_reason": None,
                    "unofficial": True,
                },
                status=201,
            )

            result = self.client.upload_file(UploadFile(path, "text/plain"))

        request = self.transport.requests[0]
        self.assertIn("multipart/form-data", request.headers["Content-Type"])
        self.assertIn(b"hello", request.body or b"")
        self.assertEqual("file_1", result.id)

    def test_error_envelope_becomes_typed_exception(self) -> None:
        self.respond(
            {
                "error": {
                    "message": "Unknown conversation",
                    "type": "conversation_not_found",
                    "code": "conversation_not_found",
                }
            },
            status=404,
        )

        with self.assertRaises(GeminiApiError) as raised:
            self.client.get_conversation("missing")

        self.assertEqual(404, raised.exception.status_code)
        self.assertEqual("conversation_not_found", raised.exception.code)


if __name__ == "__main__":
    unittest.main()
