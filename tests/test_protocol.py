from __future__ import annotations

import json
import unittest
from urllib.parse import parse_qs

from gemini_webapi.errors import ProtocolError
from gemini_webapi.diagnostics import redacted_stream_report
from gemini_webapi.models import ConversationState, ModelMode
from gemini_webapi.protocol import (
    BatchRPC,
    IncrementalTextProjector,
    UpstreamAttachment,
    build_stream_generate_form,
    iter_snapshots,
    iter_rpc_payloads,
)
from gemini_webapi.transport import _model_request_headers


class RequestCodecTests(unittest.TestCase):
    def test_request_positions_are_isolated_and_stable(self) -> None:
        form = build_stream_generate_form(
            "hello",
            mode=ModelMode.THINKING,
            thinking_level=2,
            language="en",
            state=ConversationState("conversation", "response", "choice"),
            xsrf_token="token",
        )
        outer = json.loads(form["f.req"])
        request = json.loads(outer[1])

        self.assertEqual(len(request), 102)
        self.assertEqual(request[0][0], "hello")
        self.assertEqual(request[2][:3], ["conversation", "response", "choice"])
        self.assertEqual(request[17], [[2]])
        self.assertEqual(request[79], 2)
        self.assertEqual(form["at"], "token")

    def test_request_is_safe_to_form_encode(self) -> None:
        form = build_stream_generate_form(
            "hello & goodbye",
            mode=ModelMode.FAST,
            thinking_level=4,
            language="en",
        )
        encoded = __import__("urllib.parse").parse.urlencode(form)
        decoded = parse_qs(encoded)
        self.assertEqual(decoded["f.req"], [form["f.req"]])

    def test_image_and_document_attachments_use_private_request_codec(self) -> None:
        attachments = (
            UpstreamAttachment("/opaque/image", "screen.png", "image/png"),
            UpstreamAttachment("/opaque/document", "resume.pdf", "application/pdf"),
        )
        form = build_stream_generate_form(
            "Use both originals",
            mode=ModelMode.THINKING,
            thinking_level=3,
            language="en",
            attachments=attachments,
        )
        request = json.loads(json.loads(form["f.req"])[1])
        self.assertEqual(
            request[0][3],
            [
                [["/opaque/image"], "screen.png"],
                [["/opaque/document"], "resume.pdf"],
            ],
        )
        self.assertNotIn("/opaque/image", repr(attachments[0]))
        self.assertNotIn("/opaque/document", repr(attachments[1]))

    def test_deep_research_flags_are_isolated_from_normal_generation(self) -> None:
        form = build_stream_generate_form(
            "research this",
            mode=ModelMode.PRO,
            thinking_level=0,
            language="en",
            deep_research=True,
        )
        request = json.loads(json.loads(form["f.req"])[1])
        self.assertTrue(request[3].startswith("!"))
        self.assertEqual(len(request[4]), 32)
        self.assertEqual(request[6], [1])
        self.assertEqual(request[17], [[0]])
        self.assertEqual(request[41], [1])
        self.assertEqual(request[49], 1)
        self.assertEqual(request[54], [[[[[1]]]]])
        self.assertEqual(request[55], [[1]])
        self.assertEqual(request[68], 2)
        self.assertEqual(request[79], int(ModelMode.PRO))

    def test_batch_rpc_serialization_is_named_and_stable(self) -> None:
        request = BatchRPC("kwDCne", '["research-id"]')
        self.assertEqual(
            request.serialize(), ["kwDCne", '["research-id"]', None, "generic"]
        )

    def test_current_model_selection_is_carried_in_private_headers(self) -> None:
        headers = _model_request_headers(
            "56fdd199312815e2", capacity=2, request_uuid="REQUEST-UUID"
        )
        model_header = json.loads(headers["x-goog-ext-525001261-jspb"])
        self.assertEqual(model_header[4], "56fdd199312815e2")
        self.assertEqual(model_header[11], 2)
        self.assertEqual(
            json.loads(headers["x-goog-ext-525005358-jspb"]),
            ["REQUEST-UUID", 1],
        )


class ResponseCodecTests(unittest.TestCase):
    @staticmethod
    def frame(text: str, *, conversation: str = "c", response: str = "r") -> bytes:
        payload: list[object | None] = [None] * 5
        payload[1] = [conversation, response]
        payload[4] = [["choice", [text], None, None, []]]
        envelope = [["wrb.fr", "RxAFq", json.dumps(payload), None, None, None, "generic"]]
        return (json.dumps(envelope) + "\n").encode()

    def test_anti_xssi_and_size_lines_are_ignored(self) -> None:
        snapshots = list(
            iter_snapshots([b")]}\'\n", b"123\n", self.frame("Hello"), b"\n"])
        )
        self.assertEqual(len(snapshots), 1)
        self.assertEqual(snapshots[0].text, "Hello")
        self.assertEqual(snapshots[0].state.conversation_id, "c")
        self.assertEqual(snapshots[0].state.response_id, "r")
        self.assertEqual(snapshots[0].state.choice_id, "choice")

    def test_unrelated_rpc_is_ignored(self) -> None:
        envelope = [["wrb.fr", "OtherId", "[]"]]
        self.assertEqual(list(iter_snapshots([json.dumps(envelope)])), [])

    def test_named_batch_rpc_payload_is_decoded(self) -> None:
        payload = [["status", "safe"]]
        envelope = [["wrb.fr", "kwDCne", json.dumps(payload)]]
        self.assertEqual(
            list(iter_rpc_payloads([json.dumps(envelope)], "kwDCne")), [payload]
        )

    def test_current_null_rpc_id_is_accepted(self) -> None:
        payload: list[object | None] = [None] * 5
        payload[1] = ["conversation", "response"]
        payload[4] = [["choice", ["OK"]]]
        envelope = [["wrb.fr", None, json.dumps(payload)]]
        snapshots = list(iter_snapshots([json.dumps(envelope)]))
        self.assertEqual(snapshots[0].text, "OK")

    def test_diagnostic_redacts_arbitrary_strings(self) -> None:
        report = redacted_stream_report([self.frame("sensitive answer")])
        rendered = json.dumps(report)
        self.assertNotIn("sensitive answer", rendered)
        self.assertIn('"length": 16', rendered)


class IncrementalTextProjectorTests(unittest.TestCase):
    def test_trailing_rewrite_is_held_back(self) -> None:
        projector = IncrementalTextProjector(holdback=5)
        self.assertEqual(projector.update("Hello worl"), "Hello")
        self.assertEqual(projector.update("Hello world!"), " w")
        self.assertEqual(projector.finish(), "orld!")

    def test_rewrite_of_emitted_text_fails(self) -> None:
        projector = IncrementalTextProjector(holdback=2)
        self.assertEqual(projector.update("abcdef"), "abcd")
        with self.assertRaises(ProtocolError):
            projector.update("abZZef")


if __name__ == "__main__":
    unittest.main()
