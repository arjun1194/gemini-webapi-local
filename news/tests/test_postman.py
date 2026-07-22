from __future__ import annotations

import json
from pathlib import Path
import unittest
from urllib.parse import urlsplit


ROOT = Path(__file__).parents[1]
COLLECTION = ROOT / "postman" / "Google News Web API Local.postman_collection.json"
ENVIRONMENT = ROOT / "postman" / "Google News Web API Local.postman_environment.json"


def requests(value: object):
    if isinstance(value, dict):
        if isinstance(value.get("request"), dict):
            yield value["request"]
        for child in value.values():
            yield from requests(child)
    elif isinstance(value, list):
        for child in value:
            yield from requests(child)


class PostmanTests(unittest.TestCase):
    def setUp(self) -> None:
        self.collection = json.loads(COLLECTION.read_text())
        self.environment = json.loads(ENVIRONMENT.read_text())
        self.requests = list(requests(self.collection))

    def test_collection_covers_every_route_shape(self) -> None:
        routes = {
            (request["method"], urlsplit(request["url"].replace("{{baseUrl}}", "http://local")).path)
            for request in self.requests
        }
        self.assertEqual(
            routes,
            {
                ("GET", "/health"),
                ("GET", "/openapi.json"),
                ("GET", "/v1/capabilities"),
                ("GET", "/v1/editions"),
                ("GET", "/v1/topics"),
                ("GET", "/v1/top-stories"),
                ("GET", "/v1/search"),
                ("GET", "/v1/topics/TECHNOLOGY"),
                ("GET", "/v1/custom-topics/{{customTopicId}}"),
                ("GET", "/v1/publications"),
                ("GET", "/v1/publications/{{publicationId}}"),
                ("GET", "/v1/local"),
                ("GET", "/v1/stories/{{storyId}}"),
                ("POST", "/v1/search:batch"),
                ("GET", "/v1/articles/{{articleId}}/resolve"),
                ("POST", "/v1/articles:resolve"),
            },
        )

    def test_collection_has_no_google_cookie_or_auth_material(self) -> None:
        rendered = json.dumps(self.collection).lower()
        self.assertNotIn("cookie:", rendered)
        self.assertNotIn("sapisid", rendered)
        self.assertNotIn("__secure", rendered)

    def test_environment_defaults_to_loopback_and_empty_key(self) -> None:
        values = {item["key"]: item["value"] for item in self.environment["values"]}
        self.assertEqual(values["baseUrl"], "http://127.0.0.1:8797")
        self.assertEqual(values["apiKey"], "")

    def test_every_json_body_is_valid_after_variable_substitution(self) -> None:
        for request in self.requests:
            body = request.get("body")
            if not body:
                continue
            raw = body["raw"].replace("{{articleId}}", "ARTICLE123")
            json.loads(raw)


if __name__ == "__main__":
    unittest.main()
