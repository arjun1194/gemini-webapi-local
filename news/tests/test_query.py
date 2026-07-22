from __future__ import annotations

from datetime import date
import unittest

from news_webapi.errors import ValidationError
from news_webapi.query import build_search_query, local_query, publication_query


class SearchQueryTests(unittest.TestCase):
    def test_all_supported_filters_have_explicit_syntax(self) -> None:
        rendered = build_search_query(
            "artificial intelligence",
            exact_phrase="model safety",
            any_terms=("OpenAI", "Google DeepMind"),
            exclude_terms=("rumor",),
            sources=("BBC News",),
            sites=("example.com",),
            exclude_sites=("spam.example",),
            location="New Delhi",
            after=date(2026, 7, 1),
            before="2026-07-18",
        )
        self.assertIn('"model safety"', rendered)
        self.assertIn('(OpenAI OR "Google DeepMind")', rendered)
        self.assertIn('-rumor', rendered)
        self.assertIn('source:"BBC News"', rendered)
        self.assertIn('site:example.com', rendered)
        self.assertIn('-site:spam.example', rendered)
        self.assertIn('location:"New Delhi"', rendered)
        self.assertIn('after:2026-07-01', rendered)
        self.assertIn('before:2026-07-18', rendered)

    def test_relative_and_absolute_ranges_cannot_conflict(self) -> None:
        with self.assertRaisesRegex(ValidationError, "cannot be combined"):
            build_search_query("AI", when="24h", after="2026-07-01")

    def test_malformed_relative_range_is_rejected(self) -> None:
        with self.assertRaisesRegex(ValidationError, "must look like"):
            build_search_query("AI", when="today")

    def test_publication_auto_detects_domains(self) -> None:
        self.assertEqual(publication_query("bbc.com"), "site:bbc.com")
        self.assertEqual(publication_query("BBC News"), 'source:"BBC News"')

    def test_local_query_uses_location_operator(self) -> None:
        self.assertEqual(
            local_query("New Delhi", query="transport"),
            'transport location:"New Delhi"',
        )

    def test_header_controls_and_invalid_domains_are_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            build_search_query("safe\nunsafe")
        with self.assertRaises(ValidationError):
            publication_query("not a domain", by="domain")


if __name__ == "__main__":
    unittest.main()
