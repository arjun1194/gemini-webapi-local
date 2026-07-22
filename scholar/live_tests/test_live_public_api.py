from __future__ import annotations

import os
import unittest

from scholar_webapi import HumanVerificationRequiredError, ScholarClient


@unittest.skipUnless(
    os.environ.get("SCHOLAR_WEB_RUN_LIVE") == "1",
    "set SCHOLAR_WEB_RUN_LIVE=1 to call current public Scholar pages",
)
class LivePublicContractTests(unittest.TestCase):
    def test_search_and_citation_dialog(self) -> None:
        client = ScholarClient()
        try:
            page = client.search(
                "large language models",
                page_size=1,
            )
        except HumanVerificationRequiredError as exc:
            self.skipTest(str(exc))
        self.assertGreaterEqual(len(page.items), 1)
        paper = page.items[0]
        self.assertTrue(paper.id)
        self.assertTrue(paper.title)
        self.assertTrue(
            paper.google_url.startswith("https://scholar.google.com/")
        )

        try:
            bundle = client.citation(
                paper.id,
                position=paper.position,
            )
        except HumanVerificationRequiredError as exc:
            self.skipTest(str(exc))
        styles = dict(bundle.formatted)
        self.assertIn("APA", styles)
        self.assertTrue(dict(bundle.export_links))


if __name__ == "__main__":
    unittest.main()
