from __future__ import annotations

from http.client import HTTPConnection
import json
import threading
import unittest

from scholar_webapi.client import ScholarClient
from scholar_webapi.config import Settings
from scholar_webapi.server import ScholarAPIServer
from test_client import FakeTransport


class HTTPServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = Settings(
            host="127.0.0.1",
            port=0,
            local_api_key="local-test-key",
        )
        self.client = ScholarClient(
            self.settings,
            transport=FakeTransport(),  # type: ignore[arg-type]
        )
        self.server = ScholarAPIServer(
            self.settings,
            client=self.client,
        )
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            daemon=True,
        )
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
        authorized: bool = True,
    ) -> tuple[int, dict[str, object]]:
        connection = HTTPConnection("127.0.0.1", self.port, timeout=2)
        headers: dict[str, str] = {}
        if authorized:
            headers["Authorization"] = "Bearer local-test-key"
        payload = None
        if body is not None:
            payload = json.dumps(body)
            headers["Content-Type"] = "application/json"
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        raw = response.read()
        status = response.status
        connection.close()
        return status, json.loads(raw)

    def test_health_openapi_and_auth_boundary(self) -> None:
        status, health = self.request(
            "GET",
            "/health",
            authorized=False,
        )
        self.assertEqual(status, 200)
        self.assertFalse(health["account_session_used"])
        self.assertFalse(health["bulk_access_supported"])
        status, document = self.request(
            "GET",
            "/openapi.json",
            authorized=False,
        )
        self.assertEqual(status, 200)
        self.assertIn("/v1/search", document["paths"])
        status, error = self.request(
            "GET",
            "/v1/search?q=test",
            authorized=False,
        )
        self.assertEqual(status, 401)
        self.assertEqual(error["error"]["code"], "invalid_api_key")

    def test_search_relationship_profile_and_export_routes(self) -> None:
        routes = (
            "/v1/search?q=research&author=Ada&year_from=2020",
            "/v1/papers/PaperResult01",
            "/v1/papers/123456789/citations",
            "/v1/papers/PaperResult01/related",
            "/v1/papers/123456789/versions",
            "/v1/papers/PaperResult01/citation",
            "/v1/papers/PaperResult01/citation/export?format=bibtex",
            "/v1/authors:search?q=Ada",
            "/v1/authors/AuthorOne01",
            "/v1/authors/AuthorOne01/articles/ArticleKey01",
        )
        for route in routes:
            with self.subTest(route=route):
                status, body = self.request("GET", route)
                self.assertEqual(status, 200)
                self.assertIn("object", body)

    def test_batch_and_invalid_requests_have_stable_shapes(self) -> None:
        status, result = self.request(
            "POST",
            "/v1/search:batch",
            {
                "requests": [
                    {"query": "first"},
                    {"query": "second", "scope": "title"},
                ]
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(result["data"]), 2)
        status, error = self.request(
            "GET",
            "/v1/search?q=&page_size=0",
        )
        self.assertEqual(status, 400)
        self.assertEqual(
            error["error"]["code"],
            "invalid_request_error",
        )


if __name__ == "__main__":
    unittest.main()
