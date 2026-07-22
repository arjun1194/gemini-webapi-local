from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
import unittest
from unittest.mock import patch

from news_webapi.__main__ import main
from news_webapi.models import ArticleResolution


class _FakeClient:
    def __init__(self, _settings: object) -> None:
        pass

    def resolve_article(self, article: str) -> ArticleResolution:
        return ArticleResolution(
            article,
            f"https://news.google.com/rss/articles/{article}",
            "https://publisher.example/story",
        )


class CLITests(unittest.TestCase):
    def test_resolve_does_not_require_feed_pagination_arguments(self) -> None:
        output = io.StringIO()
        with patch("news_webapi.__main__.NewsClient", _FakeClient):
            with redirect_stdout(output):
                status = main(["resolve", "CURRENTARTICLE123"])
        self.assertEqual(status, 0)
        body = json.loads(output.getvalue())
        self.assertEqual(body["publisher_url"], "https://publisher.example/story")


if __name__ == "__main__":
    unittest.main()
