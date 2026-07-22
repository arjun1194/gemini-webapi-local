from __future__ import annotations

import unittest

from scholar_webapi.client import ScholarClient
from scholar_webapi.config import Settings
from scholar_webapi.mcp_tools import ScholarTools
from test_client import FakeTransport


class McpToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.transport = FakeTransport()
        client = ScholarClient(
            Settings(),
            transport=self.transport,  # type: ignore[arg-type]
        )
        self.tools = ScholarTools(client)

    def test_complete_tool_surface_is_read_only(self) -> None:
        definitions = self.tools.definitions()
        names = {tool["name"] for tool in definitions}
        self.assertEqual(
            names,
            {
                "scholar_search",
                "scholar_batch_search",
                "scholar_paper",
                "scholar_cited_by",
                "scholar_related",
                "scholar_versions",
                "scholar_citation",
                "scholar_export_citation",
                "scholar_search_authors",
                "scholar_author_profile",
                "scholar_profile_article",
            },
        )
        self.assertTrue(
            all(tool["annotations"]["readOnlyHint"] for tool in definitions)
        )
        self.assertTrue(
            all(
                not tool["annotations"]["destructiveHint"]
                for tool in definitions
            )
        )

    def test_search_profile_and_citation_dispatch(self) -> None:
        search = self.tools.call(
            "scholar_search",
            {"query": "research", "page_size": 10},
        )
        profile = self.tools.call(
            "scholar_author_profile",
            {"author_id": "AuthorOne01"},
        )
        citation = self.tools.call(
            "scholar_citation",
            {"paper_id": "PaperResult01"},
        )
        self.assertEqual(search["object"], "scholar.search_page")
        self.assertEqual(profile["object"], "scholar.author_profile")
        self.assertEqual(citation["object"], "scholar.citation_bundle")


if __name__ == "__main__":
    unittest.main()
