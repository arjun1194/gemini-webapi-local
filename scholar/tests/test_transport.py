from __future__ import annotations

from pathlib import Path
import unittest

from scholar_webapi.config import Settings
from scholar_webapi.errors import (
    HumanVerificationRequiredError,
    UpstreamError,
)
from scholar_webapi.models import CitationFormat
from scholar_webapi.protocol import parse_citation_bundle
from scholar_webapi.transport import (
    GoogleScholarTransport,
    _validate_upstream_url,
)


FIXTURES = Path(__file__).parent / "fixtures"


class FakeResponse:
    def __init__(self, body: bytes, url: str) -> None:
        self.body = body
        self.url = url
        self.closed = False

    def read(self, amount: int) -> bytes:
        return self.body[:amount]

    def geturl(self) -> str:
        return self.url

    def close(self) -> None:
        self.closed = True


class FakeOpener:
    def __init__(self, body: bytes) -> None:
        self.body = body
        self.calls = []

    def open(self, request, timeout):
        self.calls.append((request, timeout))
        return FakeResponse(self.body, request.full_url)


class TransportTests(unittest.TestCase):
    def test_search_is_cached_and_does_not_send_cookies(self) -> None:
        opener = FakeOpener((FIXTURES / "search.html").read_bytes())
        transport = GoogleScholarTransport(
            Settings(retry_attempts=0),
            opener=opener,
            monotonic=lambda: 1.0,
            sleep=lambda _seconds: None,
        )
        params = {
            "hl": "en",
            "as_q": "research",
            "start": "0",
            "num": "10",
        }
        first = transport.search(params, query="research", start=0)
        second = transport.search(params, query="research", start=0)
        self.assertFalse(first.cached)
        self.assertTrue(second.cached)
        self.assertEqual(len(opener.calls), 1)
        headers = dict(opener.calls[0][0].header_items())
        self.assertNotIn("Cookie", headers)
        self.assertIn("Chrome/136.0", headers["User-agent"])

    def test_human_verification_is_a_first_class_error(self) -> None:
        opener = FakeOpener((FIXTURES / "captcha.html").read_bytes())
        transport = GoogleScholarTransport(
            Settings(retry_attempts=0),
            opener=opener,
            sleep=lambda _seconds: None,
        )
        with self.assertRaises(HumanVerificationRequiredError):
            transport.search(
                {"hl": "en", "as_q": "test", "start": "0"},
                query="test",
                start=0,
            )

    def test_signed_exports_are_allowlisted_but_arbitrary_origins_are_not(self) -> None:
        bundle = parse_citation_bundle(
            (FIXTURES / "citation.html").read_bytes(),
            paper_id="PaperResult01",
        )
        opener = FakeOpener(b"@article{example}")
        transport = GoogleScholarTransport(
            Settings(retry_attempts=0),
            opener=opener,
            sleep=lambda _seconds: None,
        )
        exported = transport.citation_export(
            bundle,
            CitationFormat.BIBTEX,
        )
        self.assertEqual(exported.content, "@article{example}")
        with self.assertRaises(UpstreamError):
            _validate_upstream_url(
                "https://example.com/scholar.bib",
                allow_export=True,
            )
        with self.assertRaises(UpstreamError):
            _validate_upstream_url(
                "https://scholar.googleusercontent.com/other",
                allow_export=True,
            )


if __name__ == "__main__":
    unittest.main()
