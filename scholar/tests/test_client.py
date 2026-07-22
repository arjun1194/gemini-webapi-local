from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
import unittest

from scholar_webapi.client import ScholarClient
from scholar_webapi.config import Settings
from scholar_webapi.errors import ValidationError
from scholar_webapi.models import (
    CitationExport,
    CitationFormat,
    SearchRequest,
)
from scholar_webapi.protocol import (
    parse_author_profile,
    parse_author_search_page,
    parse_citation_bundle,
    parse_profile_article,
    parse_search_page,
)


FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 7, 18, tzinfo=UTC)


class FakeTransport:
    def __init__(self) -> None:
        self.search_calls: list[tuple[dict[str, str], str, int]] = []
        self.author_calls: list[dict[str, str]] = []
        self.profile_calls: list[dict[str, str]] = []
        self.article_calls: list[dict[str, str]] = []
        self.citation_calls: list[dict[str, str]] = []
        self.export_calls: list[CitationFormat] = []

    def search(self, params, *, query, start):
        self.search_calls.append((params, query, start))
        return parse_search_page(
            (FIXTURES / "search.html").read_bytes(),
            query=query,
            google_url="https://scholar.google.com/scholar",
            start=start,
            fetched_at=NOW,
        )

    def search_authors(self, params, *, query):
        self.author_calls.append(params)
        return parse_author_search_page(
            (FIXTURES / "author_search.html").read_bytes(),
            query=query,
            google_url="https://scholar.google.com/citations",
            fetched_at=NOW,
        )

    def author_profile(self, params, *, author_id, start, page_size):
        self.profile_calls.append(params)
        return parse_author_profile(
            (FIXTURES / "profile.html").read_bytes(),
            author_id=author_id,
            google_url="https://scholar.google.com/citations",
            start=start,
            page_size=page_size,
            fetched_at=NOW,
        )

    def profile_article(self, params, *, author_id, citation_id):
        self.article_calls.append(params)
        return parse_profile_article(
            (FIXTURES / "profile_article.html").read_bytes(),
            author_id=author_id,
            citation_id=citation_id,
            google_url="https://scholar.google.com/citations",
            fetched_at=NOW,
        )

    def citation_bundle(self, params, *, paper_id):
        self.citation_calls.append(params)
        return parse_citation_bundle(
            (FIXTURES / "citation.html").read_bytes(),
            paper_id=paper_id,
            fetched_at=NOW,
        )

    def citation_export(self, bundle, format):
        self.export_calls.append(format)
        return CitationExport(
            bundle.paper_id,
            format,
            "@article{example}",
            dict(bundle.export_links)[format],
            NOW,
        )


class ClientTests(unittest.TestCase):
    def setUp(self) -> None:
        self.transport = FakeTransport()
        self.client = ScholarClient(
            Settings(language="en"),
            transport=self.transport,  # type: ignore[arg-type]
        )

    def test_search_batch_and_paper_lookup_share_transport(self) -> None:
        page = self.client.search(
            "research",
            authors=("Ada Example",),
            year_from=2020,
            sort="date",
        )
        self.assertEqual(page.items[0].id, "PaperResult01")
        params = self.transport.search_calls[-1][0]
        self.assertEqual(params["as_sauthors"], "Ada Example")
        self.assertEqual(params["scisbd"], "1")

        pages = self.client.batch_search(
            (
                SearchRequest("first"),
                SearchRequest("second", scope="title"),
            )
        )
        self.assertEqual(len(pages), 2)
        self.assertEqual(self.client.paper("PaperResult01").title, "A useful research paper")

    def test_relationship_profile_and_citation_use_cases(self) -> None:
        self.client.cited_by("123456789")
        self.client.related("PaperResult01")
        self.client.versions("123456789")
        self.assertIn("cites", self.transport.search_calls[-3][0])
        self.assertIn("related:", self.transport.search_calls[-2][0]["q"])
        self.assertIn("cluster", self.transport.search_calls[-1][0])

        authors = self.client.search_authors("Ada")
        profile = self.client.author_profile("AuthorOne01", sort="year")
        article = self.client.profile_article("AuthorOne01", "ArticleKey01")
        self.assertEqual(authors.items[0].name, "Ada Example")
        self.assertEqual(profile.name, "Ada Example")
        self.assertEqual(article.id, "AuthorOne01:ArticleKey01")
        self.assertEqual(self.transport.profile_calls[0]["sortby"], "pubdate")

        bundle = self.client.citation("PaperResult01", position=0)
        export = self.client.export_citation(
            "PaperResult01",
            "bibtex",
        )
        self.assertEqual(len(bundle.formatted), 5)
        self.assertEqual(export.format, CitationFormat.BIBTEX)

    def test_batches_and_positions_are_bounded(self) -> None:
        with self.assertRaises(ValidationError):
            self.client.batch_search(())
        with self.assertRaises(ValidationError):
            self.client.citation("PaperResult01", position=20)
        with self.assertRaises(ValidationError):
            self.client.export_citation("PaperResult01", "csv")


if __name__ == "__main__":
    unittest.main()
