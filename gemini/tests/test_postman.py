from __future__ import annotations

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
COLLECTION_PATH = ROOT / "postman" / "Gemini Web API Local.postman_collection.json"
ENVIRONMENT_PATH = ROOT / "postman" / "Gemini Web API Local.postman_environment.json"


def iter_requests(items: list[dict[str, object]]):
    for item in items:
        request = item.get("request")
        if isinstance(request, dict):
            yield request
        children = item.get("item")
        if isinstance(children, list):
            yield from iter_requests(children)


class PostmanCollectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.collection = json.loads(COLLECTION_PATH.read_text(encoding="utf-8"))
        cls.environment = json.loads(ENVIRONMENT_PATH.read_text(encoding="utf-8"))
        cls.requests = list(iter_requests(cls.collection["item"]))

    def test_collection_covers_every_supported_route_shape(self) -> None:
        actual = {
            (request["method"], request["url"]["raw"])
            for request in self.requests
        }
        expected = {
            ("GET", "{{base_url}}/health"),
            ("GET", "{{base_url}}/v1/models"),
            ("POST", "{{base_url}}/v1/chat/completions"),
            ("GET", "{{base_url}}/v1beta/models"),
            ("POST", "{{base_url}}/v1beta/models/{{model}}:generateContent"),
            ("POST", "{{base_url}}/v1beta/models/{{model}}:streamGenerateContent"),
            ("POST", "{{base_url}}/v1/models/{{model}}:generateContent"),
            ("POST", "{{base_url}}/v1/models/{{model}}:streamGenerateContent"),
            ("POST", "{{base_url}}/v1/files"),
            ("GET", "{{base_url}}/v1/files/{{file_id}}"),
            ("DELETE", "{{base_url}}/v1/files/{{file_id}}"),
            ("POST", "{{base_url}}/v1/conversations"),
            ("GET", "{{base_url}}/v1/conversations/{{conversation_id}}"),
            ("DELETE", "{{base_url}}/v1/conversations/{{conversation_id}}"),
            (
                "POST",
                "{{base_url}}/v1/conversations/{{conversation_id}}/messages",
            ),
            ("POST", "{{base_url}}/v1/research"),
            ("GET", "{{base_url}}/v1/research/{{research_id}}"),
            ("GET", "{{base_url}}/v1/research/{{research_id}}/response"),
        }
        self.assertEqual(actual, expected)

    def test_collection_never_sends_google_cookie_headers(self) -> None:
        for request in self.requests:
            header_names = {
                header.get("key", "").lower()
                for header in request.get("header", [])
                if isinstance(header, dict)
            }
            self.assertNotIn("cookie", header_names)

    def test_research_registration_has_an_idempotency_key(self) -> None:
        request = next(
            request
            for request in self.requests
            if request["method"] == "POST"
            and request["url"]["raw"] == "{{base_url}}/v1/research"
        )
        headers = {header["key"]: header["value"] for header in request["header"]}
        self.assertEqual(headers["Idempotency-Key"], "{{research_idempotency_key}}")

    def test_every_json_request_body_resolves_to_valid_json(self) -> None:
        replacements = {
            "{{prompt_json}}": '"test prompt"',
            "{{model}}": "gemini-3.5-flash",
            "{{thinking_level}}": "2",
            "{{extended_thinking}}": "false",
        }
        for request in self.requests:
            body = request.get("body")
            if not isinstance(body, dict) or body.get("mode") != "raw":
                continue
            raw = body["raw"]
            for variable, value in replacements.items():
                raw = raw.replace(variable, value)
            json.loads(raw)

    def test_environment_has_safe_local_defaults(self) -> None:
        values = {entry["key"]: entry["value"] for entry in self.environment["values"]}
        self.assertEqual(values["base_url"], "http://127.0.0.1:8787")
        self.assertEqual(values["model"], "gemini-3.5-flash")
        self.assertNotIn("cookie", values)
        self.assertNotIn("xsrf_token", values)
        self.assertIn("file_id", values)
        self.assertIn("conversation_id", values)
        self.assertIn("research_id", values)
        self.assertIn("research_idempotency_key", values)
        self.assertEqual(values["extended_thinking"], "false")


if __name__ == "__main__":
    unittest.main()
