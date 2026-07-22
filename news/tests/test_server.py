from __future__ import annotations

from datetime import UTC, datetime
from http.client import HTTPConnection
import json
from pathlib import Path
import threading
import unittest

from news_webapi.client import NewsClient
from news_webapi.config import Settings
from news_webapi.models import ArticleResolution, FeedKind
from news_webapi.protocol import extract_article_id, parse_rss_feed
from news_webapi.server import NewsAPIServer, _shutdown_when_parent_exits


FIXTURE = Path(__file__).parent / "fixtures" / "sample_feed.xml"


class _FakeTransport:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, str], FeedKind]] = []

    def fetch_feed(self, path: str, *, params: dict[str, str], kind: FeedKind):
        self.calls.append((path, params, kind))
        return parse_rss_feed(
            FIXTURE.read_bytes(),
            kind=kind,
            google_url="https://news.google.com" + path,
            fetched_at=datetime(2026, 7, 17, tzinfo=UTC),
        )

    def resolve_article(self, value: str) -> ArticleResolution:
        identifier = extract_article_id(value)
        return ArticleResolution(
            identifier,
            f"https://news.google.com/rss/articles/{identifier}",
            f"https://publisher.example/{identifier}",
        )


class HTTPServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = Settings(
            host="127.0.0.1",
            port=0,
            local_api_key="local-test-key",
        )
        self.transport = _FakeTransport()
        self.client = NewsClient(
            self.settings,
            transport=self.transport,  # type: ignore[arg-type]
        )
        self.server = NewsAPIServer(self.settings, client=self.client)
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

    def test_health_and_openapi_are_public_but_feeds_require_auth(self) -> None:
        status, health = self.request("GET", "/health", authorized=False)
        self.assertEqual(status, 200)
        self.assertFalse(health["account_session_used"])
        status, document = self.request("GET", "/openapi.json", authorized=False)
        self.assertEqual(status, 200)
        self.assertIn("/v1/search", document["paths"])
        status, body = self.request("GET", "/v1/top-stories", authorized=False)
        self.assertEqual(status, 401)
        self.assertEqual(body["error"]["code"], "invalid_api_key")

    def test_search_topic_publication_local_and_full_coverage_routes(self) -> None:
        routes = (
            "/v1/search?q=AI&when=24h&source=BBC%20News&limit=1",
            "/v1/topics/technology?limit=1",
            "/v1/custom-topics/CUSTOMTOPIC123?limit=1",
            "/v1/publications?domain=example.com&limit=1",
            "/v1/publications/PUBLICATION123?limit=1",
            "/v1/local?location=New%20Delhi&limit=1",
            "/v1/stories/STORYCLUSTER789?limit=1",
        )
        for route in routes:
            with self.subTest(route=route):
                status, body = self.request("GET", route)
                self.assertEqual(status, 200)
                self.assertEqual(body["object"], "news.feed")
                self.assertEqual(len(body["data"]), 1)
        search_query = self.transport.calls[0][1]["q"]
        self.assertIn("when:24h", search_query)
        self.assertIn('source:"BBC News"', search_query)

    def test_capabilities_topics_and_editions_are_discoverable(self) -> None:
        status, capabilities = self.request("GET", "/v1/capabilities")
        self.assertEqual(status, 200)
        self.assertTrue(capabilities["publisher_url_resolution"])
        self.assertFalse(capabilities["account_mutations"])
        status, topics = self.request("GET", "/v1/topics")
        self.assertEqual(status, 200)
        self.assertIn("TECHNOLOGY", [item["id"] for item in topics["data"]])
        status, editions = self.request("GET", "/v1/editions")
        self.assertEqual(status, 200)
        self.assertEqual(editions["data"][0]["edition"], "US:en")

    def test_batch_search_and_resolution_routes(self) -> None:
        status, searches = self.request(
            "POST",
            "/v1/search:batch",
            {
                "requests": [
                    {"query": "AI", "limit": 1},
                    {"query": "robotics", "when": "7d", "limit": 1},
                ]
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(searches["data"]), 2)
        status, resolutions = self.request(
            "POST",
            "/v1/articles:resolve",
            {"articles": ["PRIMARYARTICLE123", "RELATEDARTICLE456"]},
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(resolutions["data"]), 2)
        status, resolution = self.request(
            "GET",
            "/v1/articles/PRIMARYARTICLE123/resolve",
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            resolution["publisher_url"],
            "https://publisher.example/PRIMARYARTICLE123",
        )

    def test_invalid_input_has_stable_error_shape(self) -> None:
        status, body = self.request("GET", "/v1/search?q=&limit=0")
        self.assertEqual(status, 400)
        self.assertEqual(body["error"]["code"], "invalid_request_error")


class ParentProcessMonitorTests(unittest.TestCase):
    def test_server_stops_after_parent_exits(self) -> None:
        class FakeServer:
            stopped = False

            def shutdown(self) -> None:
                self.stopped = True

        checks = iter([True, False])
        server = FakeServer()
        _shutdown_when_parent_exits(
            server, 42, check_interval=0, is_alive=lambda _pid: next(checks)  # type: ignore[arg-type]
        )
        self.assertTrue(server.stopped)


if __name__ == "__main__":
    unittest.main()
