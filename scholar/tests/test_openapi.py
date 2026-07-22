from __future__ import annotations

import unittest

from scholar_webapi.config import Settings
from scholar_webapi.openapi import openapi_document


class OpenAPITests(unittest.TestCase):
    def test_all_public_use_cases_are_described(self) -> None:
        document = openapi_document(
            Settings(local_api_key="local-secret")
        )
        paths = document["paths"]
        for path in (
            "/v1/search",
            "/v1/search:batch",
            "/v1/papers/{paper_id}",
            "/v1/papers/{cluster_id}/citations",
            "/v1/papers/{paper_id}/related",
            "/v1/papers/{cluster_id}/versions",
            "/v1/papers/{paper_id}/citation",
            "/v1/papers/{paper_id}/citation/export",
            "/v1/authors:search",
            "/v1/authors/{author_id}",
            "/v1/authors/{author_id}/articles/{article_id}",
        ):
            self.assertIn(path, paths)
        self.assertEqual(document["openapi"], "3.1.0")
        self.assertTrue(paths["/v1/search"]["get"]["security"])
        self.assertEqual(
            document["components"]["schemas"]["SearchPage"]["properties"][
                "object"
            ]["const"],
            "scholar.search_page",
        )


if __name__ == "__main__":
    unittest.main()
