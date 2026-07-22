from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).parents[2]
POSTMAN = ROOT / "postman"
COLLECTION = POSTMAN / "Google Unofficial APIs.postman_collection.json"
ENVIRONMENT = POSTMAN / "Google Unofficial APIs Local.postman_environment.json"
GENERATOR = POSTMAN / "build_combined_collection.py"


def _requests(value: object):
    if isinstance(value, dict):
        request = value.get("request")
        if isinstance(request, dict):
            yield request
        for child in value.values():
            yield from _requests(child)
    elif isinstance(value, list):
        for child in value:
            yield from _requests(child)


class CombinedPostmanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.collection = json.loads(COLLECTION.read_text(encoding="utf-8"))
        self.environment = json.loads(ENVIRONMENT.read_text(encoding="utf-8"))

    def test_generated_artifacts_are_current(self) -> None:
        completed = subprocess.run(
            [sys.executable, str(GENERATOR), "--check"],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_all_complete_source_collections_are_included(self) -> None:
        source_paths = (
            ROOT / "gemini/postman/Gemini Web API Local.postman_collection.json",
            ROOT / "news/postman/Google News Web API Local.postman_collection.json",
            ROOT / "scholar/postman/Google Scholar Web API Local.postman_collection.json",
        )
        source_request_count = sum(
            len(list(_requests(json.loads(path.read_text(encoding="utf-8")))))
            for path in source_paths
        )
        self.assertEqual(len(self.collection["item"]), 3)
        self.assertEqual(
            len(list(_requests(self.collection))),
            source_request_count,
        )

    def test_local_keys_are_secret_and_origins_are_loopback(self) -> None:
        values = {item["key"]: item for item in self.environment["values"]}
        self.assertEqual(values["base_url"]["value"], "http://127.0.0.1:8787")
        self.assertEqual(values["baseUrl"]["value"], "http://127.0.0.1:8797")
        self.assertEqual(
            values["scholarBaseUrl"]["value"],
            "http://127.0.0.1:8807",
        )
        self.assertEqual(values["local_api_key"]["type"], "secret")
        self.assertEqual(values["apiKey"]["type"], "secret")
        self.assertEqual(values["scholarApiKey"]["type"], "secret")

    def test_no_request_sends_google_session_material(self) -> None:
        for request in _requests(self.collection):
            headers = request.get("header", [])
            header_names = {
                str(header.get("key", "")).lower()
                for header in headers
                if isinstance(header, dict)
            }
            self.assertNotIn("cookie", header_names)
            self.assertNotIn("x-goog-authuser", header_names)
            raw_url = request.get("url", "")
            if isinstance(raw_url, dict):
                raw_url = raw_url.get("raw", "")
            self.assertNotIn("/internal/session/cookies", str(raw_url))


if __name__ == "__main__":
    unittest.main()
