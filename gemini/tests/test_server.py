from __future__ import annotations

from http.client import HTTPConnection
import json
import threading
import time
import unittest

from gemini_webapi.client import GeminiClient
from gemini_webapi.config import Settings
from gemini_webapi.models import ConversationState
from gemini_webapi.research import (
    BARD_ACTIVITY_RPC,
    DEEP_RESEARCH_BOOTSTRAP_RPC,
    DEEP_RESEARCH_STATUS_RPC,
    READ_CHAT_RPC,
)
from gemini_webapi.server import GeminiAPIServer, _shutdown_when_parent_exits
from gemini_webapi.server import render_chat_prompt, render_native_prompt


class PromptRenderingTests(unittest.TestCase):
    def test_single_user_message_is_not_decorated(self) -> None:
        self.assertEqual(
            render_chat_prompt([{"role": "user", "content": "Hello"}]), "Hello"
        )

    def test_history_has_explicit_roles(self) -> None:
        prompt = render_chat_prompt(
            [
                {"role": "system", "content": "Be brief"},
                {"role": "user", "content": "Hello"},
                {"role": "assistant", "content": "Hi"},
                {"role": "user", "content": "Again"},
            ]
        )
        self.assertEqual(
            prompt,
            "System: Be brief\n\nUser: Hello\n\nAssistant: Hi\n\nUser: Again\n\nAssistant:",
        )

    def test_native_parts_are_translated(self) -> None:
        prompt = render_native_prompt(
            [{"role": "user", "parts": [{"text": "Hello"}]}],
            {"parts": [{"text": "Be kind"}]},
        )
        self.assertEqual(prompt, "System: Be kind\n\nUser: Hello\n\nAssistant:")

    def test_multimodal_input_is_rejected_explicitly(self) -> None:
        with self.assertRaisesRegex(ValueError, "only text"):
            render_chat_prompt(
                [
                    {
                        "role": "user",
                        "content": [{"type": "image_url", "image_url": {"url": "x"}}],
                    }
                ]
            )


class ParentProcessMonitorTests(unittest.TestCase):
    def test_server_stops_after_its_parent_exits(self) -> None:
        class FakeServer:
            stopped = False

            def shutdown(self) -> None:
                self.stopped = True

        checks = iter([True, False])
        server = FakeServer()
        _shutdown_when_parent_exits(
            server, 42, check_interval=0, is_alive=lambda _pid: next(checks)
        )
        self.assertTrue(server.stopped)


def _frame(text: str, turn: int) -> bytes:
    payload: list[object | None] = [None] * 5
    payload[1] = ["upstream-conversation", f"response-{turn}"]
    payload[4] = [[f"choice-{turn}", [text]]]
    return (json.dumps([["wrb.fr", None, json.dumps(payload)]]) + "\n").encode()


_RESEARCH_UUID = "123e4567-e89b-12d3-a456-426614174000"


def _research_plan_frame() -> bytes:
    candidate: list[object | None] = [None] * 13
    candidate[0] = "choice-plan"
    candidate[1] = ["Plan ready"]
    candidate[2] = {
        "56": [
            "Local AI impact",
            [[None, "Find sources", "local AI impact"]],
            "About 5 minutes",
            ["Start research"],
        ],
        "research_id": _RESEARCH_UUID,
    }
    payload: list[object | None] = [None] * 5
    payload[1] = ["c_research", "r_plan"]
    payload[4] = [candidate]
    return (json.dumps([["wrb.fr", None, json.dumps(payload)]]) + "\n").encode()


def _batch_frame(rpc_id: str, payload: object) -> bytes:
    return (json.dumps([["wrb.fr", rpc_id, json.dumps(payload)]]) + "\n").encode()


class _FakeTransport:
    def __init__(self) -> None:
        self.cookie_header: str | None = None
        self.turn = 0
        self.calls: list[dict[str, object]] = []

    def stream_generate(
        self,
        prompt: str,
        *,
        mode: object,
        thinking_level: int,
        state: ConversationState | None,
        attachments: tuple[object, ...],
        deep_research: bool = False,
        model_id: str | None = None,
        model_capacity: int = 2,
    ):
        self.turn += 1
        self.calls.append(
            {
                "mode": mode,
                "thinking_level": thinking_level,
                "state": state,
                "deep_research": deep_research,
                "model_id": model_id,
                "model_capacity": model_capacity,
            }
        )
        if deep_research and state is None:
            yield _research_plan_frame()
            return
        yield _frame(f"reply:{prompt}", self.turn)

    def batch_execute(self, payloads: tuple[object, ...]):
        rpc_id = payloads[0].rpc_id
        if rpc_id == BARD_ACTIVITY_RPC:
            return (_batch_frame(rpc_id, []),)
        if rpc_id == DEEP_RESEARCH_BOOTSTRAP_RPC:
            return (_batch_frame(rpc_id, []),)
        if rpc_id == DEEP_RESEARCH_STATUS_RPC:
            return (
                _batch_frame(
                    rpc_id,
                    [[_RESEARCH_UUID, "c_research", "immersive_entry_chip", "Report ready"]],
                ),
            )
        if rpc_id == READ_CHAT_RPC:
            candidate: list[object | None] = [None] * 9
            candidate[0] = "choice-final"
            candidate[1] = ["# Final research report"]
            candidate[8] = [2]
            turn: list[object | None] = [None] * 4
            turn[3] = [[candidate]]
            return (_batch_frame(rpc_id, [[turn]]),)
        raise AssertionError(rpc_id)

    def upload_file(self, data: bytes, *, filename: str, mime_type: str) -> str:
        return f"/opaque/{len(data)}"

    def replace_cookies(self, cookie_header: str) -> int:
        self.cookie_header = cookie_header
        return len(cookie_header.split("; "))


class HTTPServerTests(unittest.TestCase):
    def setUp(self) -> None:
        settings = Settings(
            cookie_header="SID=fake",
            host="127.0.0.1",
            port=0,
            local_api_key="local-test-key",
            cookie_sync_token="s" * 32,
        )
        self.transport = _FakeTransport()
        self.client = GeminiClient(settings, transport=self.transport)  # type: ignore[arg-type]
        self.server = GeminiAPIServer(settings, client=self.client)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(
        self,
        method: str,
        path: str,
        body: object | None = None,
        *,
        headers: dict[str, str] | None = None,
    ):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=2)
        request_headers = {"Authorization": "Bearer local-test-key"}
        request_headers.update(headers or {})
        payload = None
        if body is not None:
            payload = json.dumps(body)
            request_headers["Content-Type"] = "application/json"
        connection.request(method, path, body=payload, headers=request_headers)
        response = connection.getresponse()
        content = response.read().decode()
        connection.close()
        return response.status, response.getheader("Content-Type"), content

    def raw_request(
        self,
        method: str,
        path: str,
        payload: bytes,
        *,
        content_type: str,
        authorized: bool = True,
    ):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=2)
        headers = {"Content-Type": content_type, "Content-Length": str(len(payload))}
        if authorized:
            headers["Authorization"] = "Bearer local-test-key"
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        content = response.read().decode()
        connection.close()
        return response.status, response.getheader("Content-Type"), content

    def test_health_is_non_sensitive_and_does_not_require_auth(self) -> None:
        connection = HTTPConnection("127.0.0.1", self.port, timeout=2)
        connection.request("GET", "/health")
        response = connection.getresponse()
        body = json.loads(response.read())
        connection.close()
        self.assertEqual(response.status, 200)
        self.assertEqual(body["upstream"], "not_probed")
        self.assertTrue(body["cookie_sync_configured"])

    def test_openai_non_streaming_route(self) -> None:
        status, content_type, raw = self.request(
            "POST",
            "/v1/chat/completions",
            {
                "model": "gemini-web-fast",
                "messages": [{"role": "user", "content": "hello"}],
            },
        )
        body = json.loads(raw)
        self.assertEqual(status, 200)
        self.assertTrue(content_type.startswith("application/json"))
        self.assertEqual(body["choices"][0]["message"]["content"], "reply:hello")
        self.assertIsNone(body["usage"])

    def test_openai_streaming_route(self) -> None:
        status, content_type, raw = self.request(
            "POST",
            "/v1/chat/completions",
            {
                "model": "gemini-web-fast",
                "stream": True,
                "messages": [{"role": "user", "content": "hello"}],
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(content_type.startswith("text/event-stream"))
        self.assertIn('"content":"reply:hello"', raw)
        self.assertTrue(raw.rstrip().endswith("data: [DONE]"))

    def test_models_require_local_api_key(self) -> None:
        connection = HTTPConnection("127.0.0.1", self.port, timeout=2)
        connection.request("GET", "/v1/models")
        response = connection.getresponse()
        response.read()
        connection.close()
        self.assertEqual(response.status, 401)

    def test_cookie_sync_uses_separate_pairing_token(self) -> None:
        status, _, raw = self.request(
            "POST",
            "/internal/session/cookies",
            {
                "version": 1,
                "source": "gemini-webapi-chrome",
                "targetUrl": "https://gemini.google.com/app",
                "cookies": [
                    {"name": "SID", "value": "new-session"},
                    {"name": "SAPISID", "value": "new-sapisid"},
                ],
            },
            headers={
                "Authorization": f"Bearer {'s' * 32}",
                "X-Gemini-Cookie-Sync": "1",
            },
        )
        body = json.loads(raw)
        self.assertEqual(status, 200)
        self.assertTrue(body["ok"])
        self.assertEqual(body["cookieCount"], 2)
        self.assertEqual(self.transport.cookie_header, "SID=new-session; SAPISID=new-sapisid")
        self.assertNotIn("new-session", raw)

    def test_cookie_sync_rejects_normal_api_key(self) -> None:
        status, _, raw = self.request(
            "POST",
            "/internal/session/cookies",
            {"version": 1},
            headers={"X-Gemini-Cookie-Sync": "1"},
        )
        self.assertEqual(status, 401)
        self.assertIn("invalid_cookie_sync_token", raw)

    def test_model_sync_drives_discovery_and_versioned_model_resolution(self) -> None:
        status, _, raw = self.request(
            "POST",
            "/internal/session/models",
            {
                "version": 1,
                "source": "gemini-webapi-chrome",
                "targetUrl": "https://gemini.google.com/app",
                "complete": True,
                "models": [
                    {
                        "displayName": "3.6 Flash",
                        "description": "All-around help",
                        "upstreamModelId": "fbb127bbb056c959",
                    },
                    {
                        "displayName": "3.6 Thinking",
                        "description": "Solves complex problems",
                        "upstreamModelId": "5bf011840784117a",
                    },
                    {
                        "displayName": "3.1 Pro",
                        "description": "Advanced math & code",
                        "upstreamModelId": "9d8ca3786ebdfbea",
                    },
                ],
            },
            headers={
                "Authorization": f"Bearer {'s' * 32}",
                "X-Gemini-Cookie-Sync": "1",
            },
        )
        self.assertEqual(status, 200, raw)
        self.assertEqual(json.loads(raw)["modelCount"], 3)

        status, _, raw = self.request("GET", "/v1/models")
        self.assertEqual(status, 200)
        self.assertEqual(
            [item["id"] for item in json.loads(raw)["data"]],
            ["gemini-3.6-flash", "gemini-3.6-thinking", "gemini-3.1-pro"],
        )

        status, _, raw = self.request(
            "POST",
            "/v1/chat/completions",
            {
                "model": "gemini-3.6-flash",
                "messages": [{"role": "user", "content": "hello"}],
            },
        )
        self.assertEqual(status, 200, raw)
        self.assertEqual(self.transport.calls[-1]["model_id"], "fbb127bbb056c959")

    def test_model_discovery_includes_multimodal_stateful_capabilities(self) -> None:
        status, _, raw = self.request("GET", "/v1/models")
        data = json.loads(raw)["data"]
        capabilities = data[0]["capabilities"]
        self.assertEqual(status, 200)
        self.assertEqual(
            [item["id"] for item in data],
            ["gemini-web-fast", "gemini-web-thinking", "gemini-web-pro"],
        )
        self.assertTrue(capabilities["stateful_conversation"])
        self.assertTrue(capabilities["image_input"])
        self.assertTrue(capabilities["document_input"])
        self.assertTrue(capabilities["audio_input"])
        self.assertTrue(capabilities["extended_thinking"])
        self.assertEqual(capabilities["thinking_tiers"], ["low", "high"])
        self.assertFalse(capabilities["deep_research"])
        self.assertFalse(data[1]["capabilities"]["deep_research"])
        self.assertTrue(data[2]["capabilities"]["deep_research"])
        self.assertEqual(capabilities["thinking_levels"], [0, 1, 2, 3, 4])

    def test_extended_thinking_and_deep_research_lifecycle(self) -> None:
        status, _, raw = self.request(
            "POST",
            "/v1/chat/completions",
            {
                "model": "gemini-web-pro",
                "extended_thinking": True,
                "messages": [{"role": "user", "content": "hello"}],
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["model"], "gemini-web-pro")
        self.assertEqual(self.transport.calls[-1]["thinking_level"], 0)

        status, _, raw = self.request(
            "POST",
            "/v1/research",
            {
                "prompt": "Research local AI impact",
                "model": "gemini-web-pro",
                "extended_thinking": True,
                "sources": ["google_search"],
            },
            headers={"Idempotency-Key": "server-lifecycle-test"},
        )
        planned = json.loads(raw)
        self.assertEqual(status, 202)
        self.assertEqual(planned["status"], "planning")
        self.assertEqual(planned["thinking_tier"], "high")
        self.assertIsNone(planned["plan"])

        status, _, raw = self.request(
            "POST",
            "/v1/research",
            {
                "prompt": "Research local AI impact",
                "model": "gemini-web-pro",
                "extended_thinking": True,
                "sources": ["google_search"],
            },
            headers={"Idempotency-Key": "server-lifecycle-test"},
        )
        repeated = json.loads(raw)
        self.assertEqual(status, 202)
        self.assertEqual(repeated["id"], planned["id"])

        deadline = time.monotonic() + 2
        completed = None
        while time.monotonic() < deadline:
            status, _, raw = self.request("GET", f"/v1/research/{planned['id']}")
            completed = json.loads(raw)
            if completed["status"] == "completed":
                break
            time.sleep(0.005)
        assert completed is not None
        self.assertEqual(status, 200)
        self.assertEqual(completed["status"], "completed")
        self.assertEqual(
            completed["plan"]["steps"], ["Find sources: local AI impact"]
        )

        status, _, raw = self.request(
            "GET", f"/v1/research/{planned['id']}/response"
        )
        response = json.loads(raw)
        self.assertEqual(status, 200)
        self.assertEqual(response["response"]["text"], "# Final research report")

    def test_research_registration_requires_idempotency_key(self) -> None:
        status, _, raw = self.request(
            "POST",
            "/v1/research",
            {"prompt": "Research safely", "sources": ["google_search"]},
        )
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(raw)["error"]["code"], "invalid_request_error")

    def test_file_and_stateful_conversation_lifecycle(self) -> None:
        boundary = "server-test-boundary"
        png = b"\x89PNG\r\n\x1a\nsynthetic"
        multipart = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="screen.png"\r\n'
            "Content-Type: image/png\r\n\r\n"
        ).encode() + png + f"\r\n--{boundary}--\r\n".encode()
        status, _, raw = self.raw_request(
            "POST",
            "/v1/files",
            multipart,
            content_type=f"multipart/form-data; boundary={boundary}",
        )
        file_body = json.loads(raw)
        self.assertEqual(status, 201)
        self.assertEqual(file_body["status"], "ready")
        file_id = file_body["id"]

        status, _, raw = self.request(
            "POST",
            "/v1/conversations",
            {
                "model": "gemini-web-thinking",
                "thinking_level": 3,
                "system_instruction": "Preserve Markdown.",
                "attachment_ids": [file_id],
            },
        )
        conversation = json.loads(raw)
        self.assertEqual(status, 201)
        conversation_id = conversation["id"]

        status, _, raw = self.request(
            "POST",
            f"/v1/conversations/{conversation_id}/messages",
            {
                "content": [
                    {"type": "input_text", "text": "inspect"},
                    {"type": "input_image", "file_id": file_id},
                ],
                "stream": False,
            },
        )
        self.assertEqual(status, 200)
        self.assertIn("reply:", json.loads(raw)["choices"][0]["message"]["content"])

        status, content_type, raw = self.request(
            "POST",
            f"/v1/conversations/{conversation_id}/messages",
            {
                "content": [{"type": "input_text", "text": "follow up"}],
                "stream": True,
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(content_type.startswith("text/event-stream"))
        self.assertIn('"turn_count":2', raw)
        self.assertTrue(raw.rstrip().endswith("data: [DONE]"))

        status, _, raw = self.request("GET", f"/v1/conversations/{conversation_id}")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["turn_count"], 2)

        status, _, raw = self.request(
            "PATCH",
            f"/v1/conversations/{conversation_id}",
            {"model": "gemini-web-pro"},
        )
        updated = json.loads(raw)
        self.assertEqual(status, 200)
        self.assertEqual(updated["id"], conversation_id)
        self.assertEqual(updated["model"], "gemini-web-pro")
        self.assertEqual(updated["turn_count"], 2)

        status, _, raw = self.request(
            "POST",
            f"/v1/conversations/{conversation_id}/messages",
            {"content": [{"type": "input_text", "text": "after switch"}]},
        )
        switched_response = json.loads(raw)
        self.assertEqual(status, 200)
        self.assertEqual(switched_response["model"], "gemini-web-pro")
        self.assertEqual(switched_response["conversation"]["turn_count"], 3)

        status, _, _ = self.request("DELETE", f"/v1/conversations/{conversation_id}")
        self.assertEqual(status, 200)
        status, _, raw = self.request("GET", f"/v1/files/{file_id}")
        self.assertEqual(status, 404)
        self.assertIn("file_not_found", raw)
        status, _, raw = self.request("GET", f"/v1/conversations/{conversation_id}")
        self.assertEqual(status, 410)
        self.assertIn("conversation_deleted", raw)

    def test_reusable_audio_upload_can_feed_two_conversations(self) -> None:
        boundary = "server-audio-boundary"
        audio = b"fLaC" + b"\x00" * 32
        multipart = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="reusable"\r\n\r\n'
            "true\r\n"
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="answer-window.flac"\r\n'
            "Content-Type: audio/flac\r\n\r\n"
        ).encode() + audio + f"\r\n--{boundary}--\r\n".encode()
        status, _, raw = self.raw_request(
            "POST",
            "/v1/files",
            multipart,
            content_type=f"multipart/form-data; boundary={boundary}",
        )
        uploaded = json.loads(raw)
        self.assertEqual(status, 201, raw)
        self.assertEqual(uploaded["mime_type"], "audio/flac")
        self.assertTrue(uploaded["reusable"])

        conversation_ids: list[str] = []
        for instruction in ("Transcribe the audio.", "Answer from the audio."):
            status, _, raw = self.request("POST", "/v1/conversations", {})
            self.assertEqual(status, 201, raw)
            conversation_id = json.loads(raw)["id"]
            conversation_ids.append(conversation_id)

            status, _, raw = self.request(
                "POST",
                f"/v1/conversations/{conversation_id}/messages",
                {
                    "content": [
                        {"type": "input_text", "text": instruction},
                        {"type": "input_file", "file_id": uploaded["id"]},
                    ]
                },
            )
            response = json.loads(raw)
            self.assertEqual(status, 200, raw)
            self.assertEqual(
                response["conversation"]["attachment_ids"],
                [uploaded["id"]],
            )

        for conversation_id in conversation_ids:
            status, _, _ = self.request(
                "DELETE", f"/v1/conversations/{conversation_id}"
            )
            self.assertEqual(status, 200)

        status, _, raw = self.request("GET", f"/v1/files/{uploaded['id']}")
        self.assertEqual(status, 200, raw)
        status, _, _ = self.request("DELETE", f"/v1/files/{uploaded['id']}")
        self.assertEqual(status, 200)

    def test_new_routes_require_api_key_and_reject_per_turn_model_changes(self) -> None:
        status, _, raw = self.raw_request(
            "POST",
            "/v1/conversations",
            b"{}",
            content_type="application/json",
            authorized=False,
        )
        self.assertEqual(status, 401)
        self.assertIn("invalid_api_key", raw)

        unauthorized_routes = [
            ("POST", "/v1/files", b""),
            ("GET", "/v1/files/file_unknown", b""),
            ("DELETE", "/v1/files/file_unknown", b""),
            ("GET", "/v1/conversations/conv_unknown", b""),
            ("PATCH", "/v1/conversations/conv_unknown", b"{}"),
            ("DELETE", "/v1/conversations/conv_unknown", b""),
            ("POST", "/v1/conversations/conv_unknown/messages", b"{}"),
            ("POST", "/v1/research", b"{}"),
            ("GET", "/v1/research/research_unknown", b""),
            ("GET", "/v1/research/research_unknown/response", b""),
        ]
        for method, path, payload in unauthorized_routes:
            status, _, raw = self.raw_request(
                method,
                path,
                payload,
                content_type="application/json",
                authorized=False,
            )
            self.assertEqual(status, 401, path)
            self.assertIn("invalid_api_key", raw)

        _, _, raw = self.request("POST", "/v1/conversations", {})
        conversation_id = json.loads(raw)["id"]
        status, _, raw = self.request(
            "POST",
            f"/v1/conversations/{conversation_id}/messages",
            {
                "content": [{"type": "input_text", "text": "hello"}],
                "model": "gemini-web-pro",
            },
        )
        self.assertEqual(status, 409)
        self.assertIn("invalid_conversation_state", raw)


if __name__ == "__main__":
    unittest.main()
