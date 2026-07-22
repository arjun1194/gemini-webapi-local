from __future__ import annotations

import json
from pathlib import Path
import unittest

from news_webapi.config import Settings
from news_webapi.errors import UpstreamError
from news_webapi.models import FeedKind
from news_webapi.transport import GoogleNewsTransport, _validate_upstream_url


FIXTURE = Path(__file__).parent / "fixtures" / "sample_feed.xml"


class _Response:
    def __init__(self, body: bytes) -> None:
        self.body = body
        self.closed = False

    def read(self, maximum: int) -> bytes:
        return self.body[:maximum]

    def close(self) -> None:
        self.closed = True


class _Opener:
    def __init__(self, bodies: list[bytes]) -> None:
        self.bodies = list(bodies)
        self.requests: list[object] = []

    def open(self, request: object, *, timeout: float) -> _Response:
        self.requests.append(request)
        if not self.bodies:
            raise AssertionError("unexpected request")
        return _Response(self.bodies.pop(0))


class TransportContractTests(unittest.TestCase):
    def settings(self) -> Settings:
        return Settings(
            requests_per_minute=1_000_000,
            retry_attempts=0,
            cache_ttl_seconds=60,
        )

    def test_feed_cache_avoids_duplicate_network_requests(self) -> None:
        opener = _Opener([FIXTURE.read_bytes()])
        transport = GoogleNewsTransport(self.settings(), opener=opener)
        params = {"hl": "en-US", "gl": "US", "ceid": "US:en"}
        first = transport.fetch_feed("/rss", params=params, kind=FeedKind.TOP_STORIES)
        second = transport.fetch_feed("/rss", params=params, kind=FeedKind.TOP_STORIES)
        self.assertFalse(first.cached)
        self.assertTrue(second.cached)
        self.assertEqual(len(opener.requests), 1)

    def test_transport_rejects_cross_origin_requests_and_redirects(self) -> None:
        _validate_upstream_url("https://news.google.com/rss")
        with self.assertRaisesRegex(UpstreamError, "cross-origin"):
            _validate_upstream_url("https://publisher.example/story")

    def test_current_article_resolution_uses_page_parameters_then_named_rpc(self) -> None:
        article_id = "CURRENTARTICLE123"
        page = (
            f'<c-wiz><div data-n-a-id="{article_id}" data-n-a-ts="1784308179" '
            'data-n-a-sg="signature_123"></div></c-wiz>'
        ).encode()
        inner = '["garturlres","https://publisher.example/current"]'
        batch = (")]}'\n123\n" + json.dumps([["wrb.fr", "Fbv4je", inner]])).encode()
        opener = _Opener([page, batch])
        transport = GoogleNewsTransport(self.settings(), opener=opener)
        resolution = transport.resolve_article(article_id)
        self.assertEqual(
            resolution.publisher_url,
            "https://publisher.example/current",
        )
        self.assertEqual(len(opener.requests), 2)
        post = opener.requests[1]
        self.assertEqual(post.get_method(), "POST")  # type: ignore[attr-defined]
        self.assertIn("rpcids=Fbv4je", post.full_url)  # type: ignore[attr-defined]
        repeated = transport.resolve_article(article_id)
        self.assertTrue(repeated.cached)
        self.assertEqual(len(opener.requests), 2)


if __name__ == "__main__":
    unittest.main()
