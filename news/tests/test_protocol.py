from __future__ import annotations

import base64
from datetime import UTC, datetime
import json
from pathlib import Path
import unittest

from news_webapi.errors import ProtocolError, ValidationError
from news_webapi.models import Edition, FeedKind
from news_webapi.protocol import (
    ARTICLE_RESOLUTION_RPC,
    ResolutionParameters,
    build_resolution_form,
    decode_legacy_article_id,
    extract_article_id,
    extract_resolution_parameters,
    parse_resolution_response,
    parse_rss_feed,
)


FIXTURE = Path(__file__).parent / "fixtures" / "sample_feed.xml"


class RSSCodecTests(unittest.TestCase):
    def test_cluster_metadata_is_normalized(self) -> None:
        feed = parse_rss_feed(
            FIXTURE.read_bytes(),
            kind=FeedKind.TOP_STORIES,
            google_url="https://news.google.com/rss",
            fetched_at=datetime(2026, 7, 17, tzinfo=UTC),
        )
        self.assertEqual(feed.title, "Top stories - Google News")
        self.assertEqual(feed.language, "en-US")
        self.assertEqual(len(feed.items), 2)
        primary = feed.items[0]
        self.assertEqual(primary.title, "Primary headline")
        self.assertEqual(primary.publisher.name, "Example News")  # type: ignore[union-attr]
        self.assertEqual(primary.story_id, "STORYCLUSTER789")
        self.assertEqual(primary.image_url, "https://images.example.com/primary.jpg")
        self.assertEqual(len(primary.related), 1)
        self.assertEqual(primary.related[0].title, "A second perspective")
        self.assertEqual(primary.related[0].publisher.name, "Second Source")  # type: ignore[union-attr]
        self.assertEqual(primary.published_at.tzinfo, UTC)  # type: ignore[union-attr]
        self.assertEqual(feed.items[1].title, "Standalone report")

    def test_unsafe_or_invalid_xml_is_rejected(self) -> None:
        with self.assertRaisesRegex(ProtocolError, "prohibited"):
            parse_rss_feed(
                b'<!DOCTYPE rss [<!ENTITY x "boom">]><rss/>',
                kind=FeedKind.SEARCH,
                google_url="https://news.google.com/rss/search",
            )
        with self.assertRaisesRegex(ProtocolError, "invalid RSS"):
            parse_rss_feed(
                b"<rss>",
                kind=FeedKind.SEARCH,
                google_url="https://news.google.com/rss/search",
            )


class ArticleResolutionCodecTests(unittest.TestCase):
    def test_legacy_url_is_decoded_without_network(self) -> None:
        url = b"https://publisher.example/article"
        encoded = base64.urlsafe_b64encode(
            b"\x08\x13\x22" + bytes([len(url)]) + url + b"\xd2\x01\x00"
        ).decode().rstrip("=")
        self.assertEqual(decode_legacy_article_id(encoded), url.decode())

    def test_article_id_accepts_only_google_wrappers(self) -> None:
        self.assertEqual(extract_article_id("ARTICLE_ID-123"), "ARTICLE_ID-123")
        self.assertEqual(
            extract_article_id("https://news.google.com/rss/articles/ARTICLE_ID-123?oc=5"),
            "ARTICLE_ID-123",
        )
        with self.assertRaises(ValidationError):
            extract_article_id("https://example.com/articles/ARTICLE_ID-123")

    def test_current_page_parameters_and_rpc_form_are_isolated(self) -> None:
        article_id = "CURRENTARTICLE123"
        document = (
            f'<c-wiz><div data-n-a-id="{article_id}" '
            'data-n-a-ts="1784308179" data-n-a-sg="signature_123"></div></c-wiz>'
        )
        parameters = extract_resolution_parameters(
            document,
            expected_article_id=article_id,
        )
        self.assertEqual(parameters.timestamp, 1784308179)
        form = build_resolution_form(
            parameters,
            locale=Edition("en-US", "US", "US:en"),
        )
        outer = json.loads(form["f.req"])
        self.assertEqual(outer[0][0][0], ARTICLE_RESOLUTION_RPC)
        inner = json.loads(outer[0][0][1])
        self.assertEqual(inner[0], "garturlreq")
        self.assertEqual(inner[2], article_id)

    def test_batchexecute_response_returns_only_valid_publisher_url(self) -> None:
        inner = json.dumps(["garturlres", "https://publisher.example/story", 1])
        outer = [["wrb.fr", "Fbv4je", inner, None, None, None, "generic"]]
        response = ")]}'\n123\n" + json.dumps(outer) + "\n"
        self.assertEqual(
            parse_resolution_response(response),
            "https://publisher.example/story",
        )
        bad_inner = json.dumps(["garturlres", "javascript:alert(1)"])
        with self.assertRaises(ProtocolError):
            parse_resolution_response(json.dumps([["wrb.fr", "Fbv4je", bad_inner]]))
        credential_inner = json.dumps(
            ["garturlres", "https://user:password@publisher.example/story"]
        )
        with self.assertRaises(ProtocolError):
            parse_resolution_response(
                json.dumps([["wrb.fr", "Fbv4je", credential_inner]])
            )


if __name__ == "__main__":
    unittest.main()
