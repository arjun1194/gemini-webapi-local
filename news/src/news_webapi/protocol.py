"""Isolated codecs for Google News RSS and article-resolution RPCs."""

from __future__ import annotations

import base64
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
import json
import re
from typing import Any, Iterator
from urllib.parse import urlsplit
import xml.etree.ElementTree as ET

from .errors import ProtocolError, ValidationError
from .models import (
    ArticleReference,
    Edition,
    FeedKind,
    NewsFeed,
    NewsItem,
    Publisher,
)


ARTICLE_RESOLUTION_RPC = "Fbv4je"
ARTICLE_RESOLUTION_PATH = "/_/DotsSplashUi/data/batchexecute"
_MEDIA_NAMESPACE = "http://search.yahoo.com/mrss/"
_OPAQUE_ID = re.compile(r"^[A-Za-z0-9_-]{8,2048}$")


@dataclass(frozen=True, slots=True)
class ResolutionParameters:
    article_id: str
    timestamp: int
    signature: str


def parse_rss_feed(
    document: bytes,
    *,
    kind: FeedKind,
    google_url: str,
    fetched_at: datetime | None = None,
) -> NewsFeed:
    """Parse a bounded RSS document into system-owned news models."""

    if b"<!DOCTYPE" in document.upper() or b"<!ENTITY" in document.upper():
        raise ProtocolError("Google News feed contains a prohibited XML declaration")
    try:
        root = ET.fromstring(document)
    except ET.ParseError as exc:
        raise ProtocolError("Google News returned invalid RSS XML") from exc
    if _local_name(root.tag) != "rss":
        raise ProtocolError("Google News response is not an RSS document")
    channel = next((node for node in root if _local_name(node.tag) == "channel"), None)
    if channel is None:
        raise ProtocolError("Google News RSS document has no channel")
    title = _child_text(channel, "title") or "Google News"
    language = _child_text(channel, "language")
    last_built_at = _parse_date(_child_text(channel, "lastBuildDate"))
    items = tuple(
        _parse_item(node)
        for node in channel
        if _local_name(node.tag) == "item"
    )
    return NewsFeed(
        kind=kind,
        title=title,
        google_url=google_url,
        language=language,
        last_built_at=last_built_at,
        fetched_at=fetched_at or datetime.now(UTC),
        items=items,
    )


def extract_article_id(value: str) -> str:
    """Return and validate an opaque Google News article identifier."""

    if _OPAQUE_ID.fullmatch(value):
        return value
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or parsed.hostname != "news.google.com":
        raise ValidationError("article must be a Google News URL or opaque article ID")
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) < 2 or parts[-2] not in {"articles", "read"}:
        raise ValidationError("URL is not a Google News article wrapper")
    article_id = parts[-1]
    if not _OPAQUE_ID.fullmatch(article_id):
        raise ValidationError("Google News article ID is malformed")
    return article_id


def google_article_url(article_id: str, locale: Edition) -> str:
    article_id = extract_article_id(article_id)
    return (
        f"https://news.google.com/rss/articles/{article_id}"
        f"?hl={locale.language}&gl={locale.country}&ceid={locale.edition}"
    )


def decode_legacy_article_id(article_id: str) -> str | None:
    """Decode legacy protobuf-wrapped URLs without a network request."""

    article_id = extract_article_id(article_id)
    try:
        raw = base64.urlsafe_b64decode(article_id + "=" * (-len(article_id) % 4))
    except (ValueError, base64.binascii.Error):
        return None
    prefix = b"\x08\x13\x22"
    if raw.startswith(prefix):
        raw = raw[len(prefix) :]
    length, consumed = _read_varint(raw)
    if length is None or consumed + length > len(raw):
        return None
    candidate = raw[consumed : consumed + length]
    try:
        url = candidate.decode("utf-8")
    except UnicodeDecodeError:
        return None
    return url if _valid_publisher_url(url) else None


def extract_resolution_parameters(
    document: str,
    *,
    expected_article_id: str,
) -> ResolutionParameters:
    parser = _ResolutionParameterParser()
    parser.feed(document)
    parser.close()
    for attributes in parser.candidates:
        article_id = attributes.get("data-n-a-id")
        timestamp = attributes.get("data-n-a-ts")
        signature = attributes.get("data-n-a-sg")
        if article_id != expected_article_id or not timestamp or not signature:
            continue
        if not timestamp.isdigit() or not re.fullmatch(r"[A-Za-z0-9_-]{8,256}", signature):
            continue
        return ResolutionParameters(article_id, int(timestamp), signature)
    raise ProtocolError("Google News article page omitted URL-resolution parameters")


def build_resolution_form(
    parameters: ResolutionParameters,
    *,
    locale: Edition,
) -> dict[str, str]:
    context = [
        [
            locale.language,
            locale.country,
            ["FINANCE_TOP_INDICES", "WEB_TEST_1_0_0"],
            None,
            None,
            1,
            1,
            locale.edition,
            None,
            180,
            None,
            None,
            None,
            None,
            None,
            0,
            5,
        ],
        locale.language,
        locale.country,
        1,
        [2, 3, 4, 8],
        1,
        0,
        None,
        0,
        0,
        None,
        0,
    ]
    request = [
        "garturlreq",
        context,
        parameters.article_id,
        parameters.timestamp,
        parameters.signature,
    ]
    rpc = [
        ARTICLE_RESOLUTION_RPC,
        json.dumps(request, separators=(",", ":"), ensure_ascii=False),
        None,
        "generic",
    ]
    return {
        "f.req": json.dumps([[rpc]], separators=(",", ":"), ensure_ascii=False)
    }


def parse_resolution_response(document: bytes | str) -> str:
    text = document.decode("utf-8", errors="replace") if isinstance(document, bytes) else document
    for value in _json_values(text):
        for record in _walk_lists(value):
            if len(record) < 3 or record[0] != "wrb.fr":
                continue
            if record[1] not in {ARTICLE_RESOLUTION_RPC, None}:
                continue
            payload = record[2]
            if not isinstance(payload, str):
                continue
            try:
                decoded = json.loads(payload)
            except json.JSONDecodeError:
                continue
            if (
                isinstance(decoded, list)
                and len(decoded) >= 2
                and decoded[0] == "garturlres"
                and isinstance(decoded[1], str)
                and _valid_publisher_url(decoded[1])
            ):
                return decoded[1]
    raise ProtocolError("Google News URL-resolution response had no publisher URL")


def _parse_item(node: ET.Element) -> NewsItem:
    raw_title = _child_text(node, "title") or "Untitled"
    google_url = _child_text(node, "link") or ""
    identifier = _child_text(node, "guid") or _id_from_url(google_url) or google_url
    source_node = next(
        (child for child in node if _local_name(child.tag) == "source"),
        None,
    )
    publisher = None
    if source_node is not None:
        source_name = (source_node.text or "").strip()
        if source_name:
            publisher = Publisher(source_name, source_node.attrib.get("url"))
    description = _child_text(node, "description") or ""
    description_parser = _DescriptionParser()
    description_parser.feed(description)
    description_parser.close()
    related = description_parser.references
    title = _strip_source_suffix(raw_title, publisher.name if publisher else None)
    if related and related[0].google_url == google_url:
        title = related[0].title or title
        related = related[1:]
    story_url = description_parser.story_url
    story_id = _id_from_segment(story_url, "stories") if story_url else None
    summary = None
    if not description_parser.has_article_link:
        candidate = " ".join(description_parser.text.split())
        summary = candidate or None
    image_url = _media_url(node)
    return NewsItem(
        id=identifier,
        title=title,
        google_url=google_url,
        published_at=_parse_date(_child_text(node, "pubDate")),
        publisher=publisher,
        summary=summary,
        image_url=image_url,
        story_id=story_id,
        story_url=story_url,
        related=tuple(related),
    )


class _DescriptionParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.references: list[ArticleReference] = []
        self.story_url: str | None = None
        self.text_parts: list[str] = []
        self.has_article_link = False
        self._in_li = 0
        self._in_anchor = 0
        self._in_font = 0
        self._li_href: str | None = None
        self._li_title: list[str] = []
        self._li_source: list[str] = []

    @property
    def text(self) -> str:
        return " ".join(self.text_parts)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "li":
            self._in_li += 1
            if self._in_li == 1:
                self._li_href = None
                self._li_title = []
                self._li_source = []
        elif tag == "a":
            self._in_anchor += 1
            href = attributes.get("href")
            if href and "/stories/" in href:
                self.story_url = href
            elif href and any(segment in href for segment in ("/articles/", "/read/")):
                self.has_article_link = True
                if self._in_li and self._li_href is None:
                    self._li_href = href
        elif tag == "font":
            self._in_font += 1

    def handle_endtag(self, tag: str) -> None:
        if tag == "a":
            self._in_anchor = max(0, self._in_anchor - 1)
        elif tag == "font":
            self._in_font = max(0, self._in_font - 1)
        elif tag == "li" and self._in_li:
            if self._in_li == 1 and self._li_href:
                title = " ".join("".join(self._li_title).split())
                source_name = " ".join("".join(self._li_source).split())
                publisher = Publisher(source_name) if source_name else None
                self.references.append(
                    ArticleReference(
                        id=_id_from_url(self._li_href) or self._li_href,
                        title=title or "Untitled",
                        google_url=self._li_href,
                        publisher=publisher,
                    )
                )
            self._in_li -= 1

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.text_parts.append(data)
        if self._in_li and self._in_anchor:
            self._li_title.append(data)
        if self._in_li and self._in_font:
            self._li_source.append(data)


class _ResolutionParameterParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.candidates: list[dict[str, str | None]] = []

    def handle_starttag(self, _tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if any(name in attributes for name in ("data-n-a-id", "data-n-a-ts", "data-n-a-sg")):
            self.candidates.append(attributes)


def _json_values(document: str) -> Iterator[Any]:
    decoder = json.JSONDecoder()
    for raw_line in document.replace(")]}'", "").splitlines():
        line = raw_line.strip()
        if not line or line.isdigit():
            continue
        position = 0
        while position < len(line):
            try:
                value, end = decoder.raw_decode(line, position)
            except json.JSONDecodeError:
                break
            yield value
            position = end
            while position < len(line) and line[position].isspace():
                position += 1


def _walk_lists(value: Any) -> Iterator[list[Any]]:
    if isinstance(value, list):
        yield value
        for item in value:
            yield from _walk_lists(item)


def _read_varint(value: bytes) -> tuple[int | None, int]:
    result = 0
    shift = 0
    for index, byte in enumerate(value[:5]):
        result |= (byte & 0x7F) << shift
        if not byte & 0x80:
            return result, index + 1
        shift += 7
    return None, 0


def _valid_publisher_url(value: str) -> bool:
    parsed = urlsplit(value)
    return (
        parsed.scheme in {"http", "https"}
        and bool(parsed.hostname)
        and parsed.username is None
        and parsed.password is None
        and not any(character in value for character in ("\r", "\n", "\x00"))
    )


def _child_text(node: ET.Element, name: str) -> str | None:
    child = next((item for item in node if _local_name(item.tag) == name), None)
    if child is None or child.text is None:
        return None
    value = child.text.strip()
    return value or None


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _strip_source_suffix(title: str, source: str | None) -> str:
    if source:
        suffix = f" - {source}"
        if title.endswith(suffix):
            return title[: -len(suffix)]
    return title


def _id_from_url(url: str) -> str | None:
    for segment in ("articles", "read"):
        found = _id_from_segment(url, segment)
        if found:
            return found
    return None


def _id_from_segment(url: str, segment: str) -> str | None:
    parsed = urlsplit(url)
    parts = [part for part in parsed.path.split("/") if part]
    try:
        index = parts.index(segment)
    except ValueError:
        return None
    if index + 1 >= len(parts):
        return None
    return parts[index + 1]


def _media_url(node: ET.Element) -> str | None:
    for tag in (f"{{{_MEDIA_NAMESPACE}}}content", f"{{{_MEDIA_NAMESPACE}}}thumbnail"):
        media = node.find(tag)
        if media is not None and media.attrib.get("url"):
            return media.attrib["url"]
    return None
