from __future__ import annotations

from pathlib import Path
import unittest

from scholar_webapi.errors import (
    AuthenticationRequiredError,
    HumanVerificationRequiredError,
)
from scholar_webapi.models import CitationFormat, ResultKind
from scholar_webapi.protocol import (
    parse_author_profile,
    parse_author_search_page,
    parse_citation_bundle,
    parse_profile_article,
    parse_search_page,
)


FIXTURES = Path(__file__).parent / "fixtures"


class ProtocolTests(unittest.TestCase):
    def test_search_page_normalizes_articles_citations_and_relationships(self) -> None:
        page = parse_search_page(
            (FIXTURES / "search.html").read_bytes(),
            query="research",
            google_url="https://scholar.google.com/scholar?q=research",
            start=0,
        )
        self.assertEqual(page.estimated_total, 1234)
        self.assertEqual(page.next_start, 10)
        self.assertEqual(len(page.items), 2)
        paper = page.items[0]
        self.assertEqual(paper.id, "PaperResult01")
        self.assertEqual(paper.kind, ResultKind.ARTICLE)
        self.assertEqual(paper.title, "A useful research paper")
        self.assertEqual(paper.cluster_id, "123456789")
        self.assertEqual(paper.cited_by_count, 321)
        self.assertEqual(paper.versions_count, 4)
        self.assertEqual(paper.year, 2024)
        self.assertEqual(len(paper.authors), 2)
        self.assertEqual(paper.authors[0].profile_id, "AuthorOne01")
        self.assertEqual(paper.access_links[0].format, "pdf")
        self.assertEqual(page.items[1].kind, ResultKind.CITATION)
        self.assertIsNone(page.items[1].result_url)

    def test_author_search_and_profile_models_are_complete(self) -> None:
        search = parse_author_search_page(
            (FIXTURES / "author_search.html").read_bytes(),
            query="Ada",
            google_url="https://scholar.google.com/citations",
        )
        self.assertEqual(search.next_token, "NextToken123")
        self.assertEqual(search.items[0].id, "AuthorOne01")
        self.assertEqual(search.items[0].verified_email_domain, "example.edu")
        self.assertEqual(search.items[0].cited_by_count, 12345)

        profile = parse_author_profile(
            (FIXTURES / "profile.html").read_bytes(),
            author_id="AuthorOne01",
            google_url="https://scholar.google.com/citations?user=AuthorOne01",
            start=0,
            page_size=20,
        )
        self.assertEqual(profile.name, "Ada Example")
        self.assertEqual(profile.verified_email_domain, "example.edu")
        self.assertEqual(profile.homepage_url, "https://example.edu/ada")
        self.assertEqual(len(profile.metrics), 3)
        self.assertEqual(profile.metrics[0].all, 1234)
        self.assertEqual(profile.citations_per_year[1].count, 150)
        self.assertEqual(profile.publications[0].id, "AuthorOne01:ArticleKey01")
        self.assertEqual(profile.coauthors[0].profile_id, "Coauthor001")
        self.assertTrue(profile.has_more)

    def test_profile_article_and_citation_exports_are_parsed(self) -> None:
        article = parse_profile_article(
            (FIXTURES / "profile_article.html").read_bytes(),
            author_id="AuthorOne01",
            citation_id="AuthorOne01:ArticleKey01",
            google_url="https://scholar.google.com/citations?view_op=view_citation",
        )
        self.assertEqual(article.title, "A useful research paper")
        self.assertEqual(dict(article.fields)["Journal"], "Journal of Useful Results")
        self.assertEqual(article.description, "The complete abstract.")
        self.assertEqual(article.cited_by_count, 321)
        self.assertEqual(article.cluster_ids, ("123456789", "234567890"))
        self.assertEqual(article.citations_per_year[0].count, 100)
        self.assertEqual(article.access_links[0].format, "pdf")

        bundle = parse_citation_bundle(
            (FIXTURES / "citation.html").read_bytes(),
            paper_id="PaperResult01",
        )
        self.assertEqual(len(bundle.formatted), 5)
        self.assertIn(("APA", "Example, A. (2024). A useful research paper."), bundle.formatted)
        self.assertEqual(
            [kind for kind, _ in bundle.export_links],
            list(CitationFormat),
        )

    def test_challenges_and_sign_in_are_not_misreported_as_empty_data(self) -> None:
        for name, error in (
            ("captcha.html", HumanVerificationRequiredError),
            ("signin.html", AuthenticationRequiredError),
        ):
            with self.subTest(name=name):
                with self.assertRaises(error):
                    parse_search_page(
                        (FIXTURES / name).read_bytes(),
                        query="test",
                        google_url="https://scholar.google.com/scholar",
                        start=0,
                    )


if __name__ == "__main__":
    unittest.main()
