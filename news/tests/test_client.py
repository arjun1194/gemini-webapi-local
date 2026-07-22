from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
import unittest

from news_webapi.client import NewsClient
from news_webapi.config import Settings
from news_webapi.errors import ValidationError
from news_webapi.models import ArticleResolution, FeedKind, SearchRequest
from news_webapi.protocol import extract_article_id, parse_rss_feed


FIXTURE = Path(__file__).parent / "fixtures" / "sample_feed.xml"


class _FakeTransport:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, str], FeedKind]] = []
        self.resolutions: list[str] = []

    def fetch_feed(self, path: str, *, params: dict[str, str], kind: FeedKind):
        self.calls.append((path, params, kind))
        return parse_rss_feed(
            FIXTURE.read_bytes(),
            kind=kind,
            google_url="https://news.google.com" + path,
            fetched_at=datetime(2026, 7, 17, tzinfo=UTC),
        )

    def resolve_article(self, value: str) -> ArticleResolution:
        self.resolutions.append(value)
        article_id = extract_article_id(value)
        return ArticleResolution(
            article_id,
            value,
            f"https://publisher.example/{article_id}",
        )


class ClientUseCaseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.transport = _FakeTransport()
        self.client = NewsClient(
            Settings(language="en-IN", country="IN"),
            transport=self.transport,  # type: ignore[arg-type]
        )

    def test_top_topic_custom_publication_and_story_paths_are_explicit(self) -> None:
        self.client.top_stories(limit=1)
        self.client.topic("technology", limit=1)
        self.client.custom_topic("CUSTOMTOPIC123", limit=1)
        self.client.publication("BBC News", limit=1)
        self.client.publication_by_id("PUBLICATION123", limit=1)
        self.client.full_coverage("STORYCLUSTER789", limit=1)
        self.assertEqual(
            [call[0] for call in self.transport.calls],
            [
                "/rss",
                "/rss/headlines/section/topic/TECHNOLOGY",
                "/rss/topics/CUSTOMTOPIC123",
                "/rss/search",
                "/rss/publications/PUBLICATION123",
                "/rss/stories/STORYCLUSTER789",
            ],
        )
        self.assertEqual(self.transport.calls[0][1]["ceid"], "IN:en")
        self.assertEqual(self.transport.calls[3][1]["q"], 'source:"BBC News"')

    def test_search_filters_pagination_sorting_and_resolution(self) -> None:
        page = self.client.search(
            "AI",
            when="24h",
            sources=("BBC News",),
            limit=1,
            offset=1,
            sort="published_at",
            resolve_urls=True,
        )
        self.assertEqual(page.total, 2)
        self.assertEqual(page.offset, 1)
        self.assertEqual(len(page.items), 1)
        self.assertIsNotNone(page.items[0].resolved_url)
        self.assertEqual(len(self.transport.resolutions), 1)
        rendered = self.transport.calls[-1][1]["q"]
        self.assertIn("when:24h", rendered)
        self.assertIn('source:"BBC News"', rendered)

    def test_batch_search_is_bounded_and_preserves_order(self) -> None:
        pages = self.client.batch_search(
            (SearchRequest("first", limit=1), SearchRequest("second", limit=1))
        )
        self.assertEqual(len(pages), 2)
        with self.assertRaises(ValidationError):
            self.client.batch_search(())

    def test_invalid_topic_and_pagination_are_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            self.client.topic("weather")
        with self.assertRaises(ValidationError):
            self.client.top_stories(limit=0)


if __name__ == "__main__":
    unittest.main()
