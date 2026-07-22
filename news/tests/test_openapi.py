from __future__ import annotations

import unittest

from news_webapi.config import Settings
from news_webapi.openapi import openapi_document


class OpenAPITests(unittest.TestCase):
    def test_document_covers_every_public_route_shape(self) -> None:
        paths = set(openapi_document(Settings())["paths"])
        self.assertEqual(
            paths,
            {
                "/health",
                "/openapi.json",
                "/v1/capabilities",
                "/v1/editions",
                "/v1/topics",
                "/v1/top-stories",
                "/v1/search",
                "/v1/search:batch",
                "/v1/topics/{topic}",
                "/v1/custom-topics/{topic_id}",
                "/v1/publications",
                "/v1/publications/{publication_id}",
                "/v1/local",
                "/v1/stories/{story_id}",
                "/v1/articles/{article_id}/resolve",
                "/v1/articles:resolve",
            },
        )

    def test_server_url_uses_configured_loopback_address(self) -> None:
        document = openapi_document(Settings(host="localhost", port=9001))
        self.assertEqual(document["servers"][0]["url"], "http://localhost:9001")


if __name__ == "__main__":
    unittest.main()
