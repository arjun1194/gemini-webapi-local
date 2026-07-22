from __future__ import annotations

import unittest

from scholar_webapi.chrome_transport import ChromeScholarTransport
from scholar_webapi.config import Settings
from test_chrome_payload import search_payload


class FakeBridge:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def request(self, operation: str, url: str):
        self.calls.append((operation, url))
        return search_payload()


class ChromeTransportTests(unittest.TestCase):
    def test_search_uses_browser_job_and_local_cache(self) -> None:
        bridge = FakeBridge()
        transport = ChromeScholarTransport(
            Settings(
                transport="chrome",
                chrome_bridge_token="a" * 48,
                retry_attempts=0,
            ),
            bridge=bridge,  # type: ignore[arg-type]
            monotonic=lambda: 1.0,
            sleep=lambda _seconds: None,
        )
        params = {"hl": "en", "as_q": "research", "start": "0", "num": "10"}
        first = transport.search(params, query="research", start=0)
        second = transport.search(params, query="research", start=0)
        self.assertFalse(first.cached)
        self.assertTrue(second.cached)
        self.assertEqual(len(bridge.calls), 1)
        self.assertEqual(bridge.calls[0][0], "search_page")
        self.assertIn("as_q=research", bridge.calls[0][1])


if __name__ == "__main__":
    unittest.main()
