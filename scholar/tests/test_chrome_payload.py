from __future__ import annotations

import unittest

from scholar_webapi.chrome_payload import search_page_from_payload
from scholar_webapi.errors import ProtocolError


def search_payload() -> dict[str, object]:
    return {
        "kind": "search_page",
        "items": [
            {
                "id": "PaperResult01",
                "result_kind": "article",
                "title": "A useful research paper",
                "result_url": "https://example.edu/paper",
                "authors": [
                    {
                        "name": "Ada Example",
                        "profile_id": "AuthorOne01",
                        "profile_url": "https://scholar.google.com/citations?user=AuthorOne01",
                    }
                ],
                "publication_info": "Journal of Examples, 2024",
                "year": 2024,
                "snippet": "A public abstract snippet.",
                "cluster_id": "123456789",
                "cited_by_count": 42,
                "cited_by_url": "https://scholar.google.com/scholar?cites=123456789",
                "related_url": "https://scholar.google.com/scholar?q=related:PaperResult01",
                "versions_count": 3,
                "versions_url": "https://scholar.google.com/scholar?cluster=123456789",
                "access_links": [
                    {
                        "label": "[PDF] example.edu",
                        "url": "https://example.edu/paper.pdf",
                        "source": "example.edu",
                        "format": "pdf",
                    }
                ],
                "cached_url": None,
                "position": 0,
            }
        ],
        "estimated_total": 100,
        "next_start": 10,
    }


class ChromePayloadTests(unittest.TestCase):
    def test_normalized_metadata_maps_to_owned_models(self) -> None:
        page = search_page_from_payload(
            search_payload(),
            query="research",
            google_url="https://scholar.google.com/scholar?q=research",
            start=0,
        )
        self.assertEqual(page.items[0].authors[0].profile_id, "AuthorOne01")
        self.assertEqual(page.items[0].access_links[0].format, "pdf")
        self.assertEqual(page.items[0].position, 0)
        self.assertEqual(page.next_start, 10)

    def test_non_http_result_urls_are_rejected(self) -> None:
        payload = search_payload()
        payload["items"][0]["result_url"] = "javascript:alert(1)"  # type: ignore[index]
        with self.assertRaises(ProtocolError):
            search_page_from_payload(
                payload,
                query="research",
                google_url="https://scholar.google.com/scholar?q=research",
                start=0,
            )


if __name__ == "__main__":
    unittest.main()
