from __future__ import annotations

from io import BytesIO
import json
from types import SimpleNamespace
import unittest
from unittest import mock
from urllib.error import HTTPError
import zipfile

from gemini_webapi.client import GeminiClient
from gemini_webapi.config import Settings
from gemini_webapi.errors import (
    ConversationBusyError,
    ConversationDeletedError,
    ConversationExpiredError,
    ConversationNotFoundError,
    ConversationStateUncertainError,
    FileExpiredError,
    FileNotFoundError,
    FileTooLargeError,
    InvalidConversationStateError,
    UnsupportedMediaTypeError,
    UpstreamError,
)
from gemini_webapi.models import (
    ConversationState,
    ConversationStatus,
    FileStatus,
    InputFile,
    InputImage,
    InputText,
)
from gemini_webapi.resources import ResourceRegistry, detect_media_type
from gemini_webapi.multipart import parse_file_upload
from gemini_webapi.transport import BootstrapMetadata, GeminiWebTransport


PNG = b"\x89PNG\r\n\x1a\n" + b"synthetic-png"
PDF = b"%PDF-1.4\nsynthetic fixture\n%%EOF"
FLAC = b"fLaC" + b"\x00" * 32
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 24


def _frame(text: str, turn: int) -> bytes:
    payload: list[object | None] = [None] * 5
    payload[1] = ["upstream-conversation", f"response-{turn}"]
    payload[4] = [[f"choice-{turn}", [text]]]
    return (json.dumps([["wrb.fr", None, json.dumps(payload)]]) + "\n").encode()


class _FakeTransport:
    def __init__(self, answers: list[str] | None = None) -> None:
        self.answers = answers or ["one", "two", "three"]
        self.calls: list[dict[str, object]] = []
        self.uploads: list[tuple[bytes, str, str]] = []

    def upload_file(self, data: bytes, *, filename: str, mime_type: str) -> str:
        self.uploads.append((data, filename, mime_type))
        return f"/opaque/{len(self.uploads)}"

    def stream_generate(
        self,
        prompt: str,
        *,
        mode: object,
        thinking_level: int,
        state: ConversationState | None,
        attachments: tuple[object, ...],
        model_id: str | None = None,
        model_capacity: int = 2,
    ):
        turn = len(self.calls) + 1
        self.calls.append(
            {
                "prompt": prompt,
                "thinking_level": thinking_level,
                "state": state,
                "attachments": attachments,
            }
        )
        yield _frame(self.answers[turn - 1], turn)


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "cookie_header": "SID=synthetic",
        "max_file_bytes": 1024,
        "max_total_file_bytes": 2048,
        "file_ttl_seconds": 10.0,
        "conversation_ttl_seconds": 20.0,
    }
    values.update(overrides)
    return Settings(**values)  # type: ignore[arg-type]


class MediaValidationTests(unittest.TestCase):
    def test_supported_original_types_are_sniffed_from_bytes(self) -> None:
        self.assertEqual(detect_media_type(PNG, filename="x.bin"), "image/png")
        self.assertEqual(
            detect_media_type(b"\xff\xd8\xffsynthetic", filename="x.bin"),
            "image/jpeg",
        )
        self.assertEqual(
            detect_media_type(b"RIFF\x04\x00\x00\x00WEBP", filename="x.bin"),
            "image/webp",
        )
        self.assertEqual(detect_media_type(PDF, filename="x.bin"), "application/pdf")
        self.assertEqual(detect_media_type(FLAC, filename="audio.bin"), "audio/flac")
        self.assertEqual(detect_media_type(WAV, filename="audio.bin"), "audio/wav")
        self.assertEqual(
            detect_media_type(b"# Heading\n", filename="notes.md"),
            "text/markdown",
        )

        buffer = BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("[Content_Types].xml", "synthetic")
            archive.writestr("word/document.xml", "synthetic")
        self.assertEqual(
            detect_media_type(buffer.getvalue(), filename="resume.docx"),
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        )

    def test_mismatched_or_unsupported_content_is_rejected(self) -> None:
        with self.assertRaises(UnsupportedMediaTypeError):
            detect_media_type(PNG, filename="screen.png", claimed_mime_type="image/jpeg")
        with self.assertRaises(UnsupportedMediaTypeError):
            detect_media_type(b"\x00\x01\x02", filename="unknown.bin")

    def test_bounded_multipart_parser_accepts_only_local_bytes(self) -> None:
        boundary = "synthetic-boundary"
        body = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="reusable"\r\n\r\n'
            "true\r\n"
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="screen.png"\r\n'
            "Content-Type: image/png\r\n\r\n"
        ).encode() + PNG + f"\r\n--{boundary}--\r\n".encode()
        upload = parse_file_upload(
            f"multipart/form-data; boundary={boundary}",
            body,
            max_file_bytes=1024,
        )
        self.assertEqual(upload.data, PNG)
        self.assertTrue(upload.reusable)
        with self.assertRaises(FileTooLargeError):
            parse_file_upload(
                f"multipart/form-data; boundary={boundary}",
                body,
                max_file_bytes=4,
            )


class TransportUploadTests(unittest.TestCase):
    class _CurlMime:
        latest = None

        def __init__(self) -> None:
            self.parts = []
            self.closed = False
            TransportUploadTests._CurlMime.latest = self

        def addpart(self, **kwargs: object) -> None:
            self.parts.append(kwargs)

        def close(self) -> None:
            self.closed = True

    class _Response:
        def __init__(self, body: bytes, status_code: int = 200) -> None:
            self.content = body
            self.status_code = status_code

        def close(self) -> None:
            return None

    class _UploadSession:
        def __init__(self, *, error: bool = False) -> None:
            self.request = None
            self.error = error

        def post(self, url: str, **kwargs: object):
            self.request = {"url": url, **kwargs}
            if self.error:
                return TransportUploadTests._Response(b"private response text", 500)
            return TransportUploadTests._Response(b"/opaque/upload-reference")

    def _transport(self, upload_session: object) -> GeminiWebTransport:
        transport = object.__new__(GeminiWebTransport)
        transport.settings = SimpleNamespace(timeout_seconds=1.0)
        transport._upload_session = upload_session
        transport.bootstrap = lambda: BootstrapMetadata(  # type: ignore[method-assign]
            "secret-xsrf", "safe-build", "secret-push", 0.0
        )
        return transport

    def test_upload_sends_original_bytes_and_returns_only_opaque_reference(self) -> None:
        upload_session = self._UploadSession()
        transport = self._transport(upload_session)
        with mock.patch("gemini_webapi.transport.CurlMime", self._CurlMime):
            reference = transport.upload_file(PNG, filename="screen.png", mime_type="image/png")
        self.assertEqual(reference, "/opaque/upload-reference")
        part = self._CurlMime.latest.parts[0]
        self.assertEqual(part["data"], PNG)
        self.assertEqual(part["filename"], "screen.png")
        self.assertEqual(part["content_type"], "image/png")
        self.assertTrue(self._CurlMime.latest.closed)
        self.assertIs(upload_session.request["multipart"], self._CurlMime.latest)
        self.assertEqual(upload_session.request["headers"]["Push-ID"], "secret-push")
        self.assertNotIn("secret-push", repr(reference))

    def test_upload_errors_never_expose_url_body_bytes_or_secret_headers(self) -> None:
        transport = self._transport(self._UploadSession(error=True))
        with mock.patch("gemini_webapi.transport.CurlMime", self._CurlMime):
            with self.assertRaises(UpstreamError) as captured:
                transport.upload_file(
                    b"unique-private-file-bytes",
                    filename="private-name.png",
                    mime_type="image/png",
                )
        rendered = str(captured.exception)
        self.assertNotIn("private-upload", rendered)
        self.assertNotIn("private response", rendered)
        self.assertNotIn("unique-private-file-bytes", rendered)
        self.assertNotIn("secret-push", rendered)


class ResourceLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.now = 1000.0
        self.registry = ResourceRegistry(_settings(), clock=lambda: self.now)

    def test_upload_processing_success_failure_deletion_expiry_and_size(self) -> None:
        upload = self.registry.begin_file_upload(
            filename="screen.png",
            mime_type="image/png",
            size=len(PNG),
            reusable=False,
        )
        self.assertEqual(upload.status, FileStatus.UPLOADING)
        processing = self.registry.mark_file_processing(upload.id)
        self.assertEqual(processing.status, FileStatus.PROCESSING)
        ready = self.registry.mark_file_ready(upload.id, "/private/reference")
        self.assertEqual(ready.status, FileStatus.READY)
        self.assertNotIn("/private/reference", repr(ready))

        failed = self.registry.begin_file_upload(
            filename="failed.pdf",
            mime_type="application/pdf",
            size=len(PDF),
            reusable=False,
        )
        self.registry.mark_file_processing(failed.id)
        failed = self.registry.mark_file_failed(failed.id)
        self.assertEqual(failed.status, FileStatus.FAILED)
        self.assertNotIn("reference", failed.failure_reason or "")

        deleted = self.registry.delete_file(upload.id)
        self.assertEqual(deleted.id, upload.id)
        with self.assertRaises(FileNotFoundError):
            self.registry.get_file(upload.id)

        expiring = self.registry.begin_file_upload(
            filename="notes.txt",
            mime_type="text/plain",
            size=4,
            reusable=True,
        )
        self.now += 11
        with self.assertRaises(FileExpiredError):
            self.registry.get_file(expiring.id)

        with self.assertRaises(FileTooLargeError):
            self.registry.begin_file_upload(
                filename="large.pdf",
                mime_type="application/pdf",
                size=1025,
                reusable=False,
            )

    def test_conversation_unknown_deleted_and_expired_are_distinct(self) -> None:
        from gemini_webapi.models import resolve_model

        with self.assertRaises(ConversationNotFoundError):
            self.registry.get_conversation("conv_unknown")
        model, thinking = resolve_model("gemini-web-fast")
        created = self.registry.create_conversation(
            model=model,
            thinking_level=thinking,
            system_instruction=None,
            attachment_ids=(),
        )
        self.registry.delete_conversation(created.id)
        with self.assertRaises(ConversationDeletedError):
            self.registry.get_conversation(created.id)

        expiring = self.registry.create_conversation(
            model=model,
            thinking_level=thinking,
            system_instruction=None,
            attachment_ids=(),
        )
        self.now += 21
        with self.assertRaises(ConversationExpiredError):
            self.registry.get_conversation(expiring.id)

    def test_conversation_model_update_preserves_state_and_turn_count(self) -> None:
        from gemini_webapi.models import resolve_model

        fast, fast_thinking = resolve_model("gemini-web-fast")
        pro, pro_thinking = resolve_model("gemini-web-pro")
        created = self.registry.create_conversation(
            model=fast,
            thinking_level=fast_thinking,
            system_instruction="Keep context.",
            attachment_ids=(),
        )
        turn = self.registry.begin_turn(created.id, ())
        self.registry.commit_turn(
            created.id,
            state=ConversationState("upstream", "response", "choice"),
            file_ids=turn.file_ids,
        )

        updated = self.registry.update_conversation_model(
            created.id,
            model=pro,
            thinking_level=pro_thinking,
        )
        next_turn = self.registry.begin_turn(created.id, ())

        self.assertEqual(updated.id, created.id)
        self.assertEqual(updated.model, "gemini-web-pro")
        self.assertEqual(updated.turn_count, 1)
        self.assertEqual(
            next_turn.state,
            ConversationState("upstream", "response", "choice"),
        )
        self.assertEqual(next_turn.model.id, "gemini-web-pro")
        self.registry.fail_turn(created.id, uncertain=False)


class StatefulClientTests(unittest.TestCase):
    def test_three_turns_carry_real_state_and_system_instruction_once(self) -> None:
        transport = _FakeTransport()
        client = GeminiClient(_settings(), transport=transport)  # type: ignore[arg-type]
        image = client.upload_file(PNG, filename="screen.png", mime_type="image/png")
        chat = client.conversation(
            model="gemini-web-thinking",
            thinking_level=3,
            system_instruction="Always preserve fenced Mermaid.",
            attachment_ids=[image.id],
        )

        chat.send([InputText("first"), InputImage(image.id)])
        chat.send([InputText("second")])
        chat.send([InputText("third")])

        self.assertEqual(transport.calls[0]["state"], ConversationState())
        self.assertEqual(
            transport.calls[1]["state"],
            ConversationState("upstream-conversation", "response-1", "choice-1"),
        )
        self.assertEqual(
            transport.calls[2]["state"],
            ConversationState("upstream-conversation", "response-2", "choice-2"),
        )
        self.assertIn("Always preserve fenced Mermaid.", transport.calls[0]["prompt"])
        self.assertNotIn("Always preserve fenced Mermaid.", transport.calls[1]["prompt"])
        self.assertNotIn("Always preserve fenced Mermaid.", transport.calls[2]["prompt"])
        self.assertEqual(len(transport.calls[0]["attachments"]), 1)
        self.assertEqual(chat.info.turn_count, 3)

    def test_stream_commits_only_at_done_and_cancellation_becomes_uncertain(self) -> None:
        client = GeminiClient(_settings(), transport=_FakeTransport())  # type: ignore[arg-type]
        chat = client.conversation()
        stream = chat.stream([InputText("stream")], holdback=0)
        first = next(stream)
        self.assertEqual(first.delta, "one")
        self.assertEqual(chat.info.status, ConversationStatus.BUSY)
        self.assertEqual(chat.info.turn_count, 0)
        with self.assertRaises(ConversationBusyError):
            chat.send("racing turn")
        stream.close()
        self.assertEqual(chat.info.status, ConversationStatus.STATE_UNCERTAIN)
        self.assertEqual(chat.info.turn_count, 0)
        with self.assertRaises(ConversationStateUncertainError):
            chat.send("must not replay")

        second = client.conversation()
        events = list(second.stream("complete", holdback=0))
        self.assertTrue(events[-1].done)
        self.assertEqual(second.info.status, ConversationStatus.READY)
        self.assertEqual(second.info.turn_count, 1)

    def test_markdown_and_mermaid_are_preserved_exactly(self) -> None:
        markdown = "## Design\n\n```mermaid\nflowchart LR\nA-->B\n```\n\n`exact`"
        client = GeminiClient(
            _settings(), transport=_FakeTransport([markdown])  # type: ignore[arg-type]
        )
        response = client.conversation().send("design it")
        self.assertEqual(response.text, markdown)

    def test_model_thinking_and_document_kind_are_validated(self) -> None:
        client = GeminiClient(_settings(), transport=_FakeTransport())  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            client.conversation(thinking_level=5)
        image = client.upload_file(PNG, filename="screen.png", mime_type="image/png")
        chat = client.conversation()
        with self.assertRaises(UnsupportedMediaTypeError):
            chat.send([InputText("wrong kind"), InputFile(image.id)])

    def test_reusable_audio_file_can_be_sent_to_two_conversations(self) -> None:
        transport = _FakeTransport()
        client = GeminiClient(_settings(), transport=transport)  # type: ignore[arg-type]
        audio = client.upload_file(
            FLAC,
            filename="system-audio.flac",
            mime_type="audio/flac",
            reusable=True,
        )
        transcript = client.conversation()
        answer = client.conversation()

        transcript.send([InputText("Transcribe this audio."), InputFile(audio.id)])
        answer.send([InputText("Answer from this audio."), InputFile(audio.id)])

        self.assertEqual(len(transport.calls), 2)
        self.assertEqual(
            [attachment.mime_type for attachment in transport.calls[0]["attachments"]],
            ["audio/flac"],
        )
        self.assertEqual(
            [attachment.mime_type for attachment in transport.calls[1]["attachments"]],
            ["audio/flac"],
        )

    def test_non_reusable_attachment_is_released_with_owning_conversation(self) -> None:
        client = GeminiClient(_settings(), transport=_FakeTransport())  # type: ignore[arg-type]
        resource = client.upload_file(PDF, filename="resume.pdf", mime_type="application/pdf")
        chat = client.conversation(attachment_ids=[resource.id])
        chat.delete()
        with self.assertRaises(FileNotFoundError):
            client.get_file(resource.id)


if __name__ == "__main__":
    unittest.main()
