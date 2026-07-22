from __future__ import annotations

import unittest

from scholar_webapi.errors import ValidationError
from scholar_webapi.query import (
    author_profile_params,
    build_search_params,
    citation_id,
    relation_params,
)


class QueryTests(unittest.TestCase):
    def test_advanced_search_parameters_cover_public_filters(self) -> None:
        params = build_search_params(
            "language models",
            language="en",
            exact_phrase="chain of thought",
            any_words=("reasoning", "planning"),
            exclude_words=("marketing",),
            authors=("Ada Example",),
            publication="Journal of Tests",
            year_from=2020,
            year_to=2026,
            scope="title",
            sort="date",
            include_patents=False,
            include_citations=False,
            start=20,
            page_size=20,
        )
        self.assertEqual(params["as_q"], "language models")
        self.assertEqual(params["as_epq"], "chain of thought")
        self.assertEqual(params["as_oq"], "reasoning planning")
        self.assertEqual(params["as_sauthors"], "Ada Example")
        self.assertEqual(params["as_occt"], "title")
        self.assertEqual(params["scisbd"], "1")
        self.assertEqual(params["as_sdt"], "1,5")
        self.assertEqual(params["as_vis"], "1")
        self.assertEqual(params["start"], "20")

    def test_relation_and_profile_parameters_are_explicit(self) -> None:
        cited = relation_params(
            language="en",
            start=0,
            page_size=10,
            cluster_id="123456",
        )
        related = relation_params(
            language="en",
            start=10,
            page_size=10,
            related_id="PaperResult01",
        )
        profile = author_profile_params(
            "AuthorOne01",
            language="en",
            start=20,
            page_size=20,
            sort="year",
        )
        self.assertEqual(cited["cites"], "123456")
        self.assertIn("related:PaperResult01", related["q"])
        self.assertEqual(profile["sortby"], "pubdate")
        self.assertEqual(
            citation_id(
                "AuthorOne01:ArticleKey01",
                author_id="AuthorOne01",
            ),
            "AuthorOne01:ArticleKey01",
        )

    def test_invalid_ranges_and_identifiers_are_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            build_search_params(
                "test",
                language="en",
                year_from=2025,
                year_to=2020,
            )
        with self.assertRaises(ValidationError):
            build_search_params(
                "test",
                language="en",
                start=1000,
            )
        with self.assertRaises(ValidationError):
            relation_params(
                language="en",
                start=0,
                page_size=10,
                cluster_id="not-numeric",
            )
        with self.assertRaises(ValidationError):
            citation_id(
                "SomeoneElse:ArticleKey01",
                author_id="AuthorOne01",
            )


if __name__ == "__main__":
    unittest.main()
