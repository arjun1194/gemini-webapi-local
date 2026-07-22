from __future__ import annotations

import os
import unittest
from urllib.parse import urlsplit

from news_webapi import NewsClient, Settings


LIVE = os.environ.get("NEWS_WEB_RUN_LIVE") == "1"


@unittest.skipUnless(LIVE, "set NEWS_WEB_RUN_LIVE=1 to call Google News")
class LivePublicAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = NewsClient(
            Settings(
                language="en-US",
                country="US",
                requests_per_minute=120,
                retry_attempts=1,
            )
        )

    def test_top_search_full_coverage_and_resolution(self) -> None:
        top = self.client.top_stories(limit=10)
        self.assertGreater(top.total, 0)
        self.assertTrue(top.items[0].title)
        self.assertEqual(urlsplit(top.items[0].google_url).hostname, "news.google.com")

        search = self.client.search("artificial intelligence", when="1d", limit=3)
        self.assertGreater(search.total, 0)
        self.assertLessEqual(len(search.items), 3)

        clustered = next((item for item in top.items if item.story_id), None)
        if clustered is not None:
            coverage = self.client.full_coverage(clustered.story_id or "", limit=5)
            self.assertGreater(coverage.total, 0)

        resolution = self.client.resolve_article(top.items[0].google_url)
        parsed = urlsplit(resolution.publisher_url)
        self.assertIn(parsed.scheme, {"http", "https"})
        self.assertTrue(parsed.hostname)


if __name__ == "__main__":
    unittest.main(verbosity=2)
