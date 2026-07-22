"""Validation and mapping for normalized Scholar Chrome-extension payloads."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlsplit

from .errors import ProtocolError
from .models import (
    AccessLink,
    AuthorProfile,
    AuthorReference,
    AuthorSearchPage,
    AuthorSearchResult,
    CitationBundle,
    CitationExport,
    CitationFormat,
    CitationMetric,
    ProfileArticle,
    ProfilePublication,
    ResultKind,
    ScholarPaper,
    ScholarSearchPage,
    YearCount,
)


def search_page_from_payload(
    payload: dict[str, Any],
    *,
    query: str,
    google_url: str,
    start: int,
) -> ScholarSearchPage:
    _kind(payload, "search_page")
    items = tuple(_paper(item, index) for index, item in enumerate(_list(payload, "items")))
    return ScholarSearchPage(
        query=query,
        google_url=google_url,
        fetched_at=datetime.now(UTC),
        items=items,
        start=start,
        page_size=len(items),
        estimated_total=_optional_int(payload.get("estimated_total")),
        next_start=_optional_int(payload.get("next_start")),
    )


def author_search_from_payload(
    payload: dict[str, Any],
    *,
    query: str,
    google_url: str,
) -> AuthorSearchPage:
    _kind(payload, "author_search_page")
    items = tuple(_author_search_result(item) for item in _list(payload, "items"))
    return AuthorSearchPage(
        query=query,
        google_url=google_url,
        fetched_at=datetime.now(UTC),
        items=items,
        next_token=_optional_text(payload.get("next_token")),
    )


def author_profile_from_payload(
    payload: dict[str, Any],
    *,
    author_id: str,
    google_url: str,
    start: int,
    page_size: int,
) -> AuthorProfile:
    _kind(payload, "author_profile")
    return AuthorProfile(
        id=author_id,
        name=_text(payload, "name"),
        profile_url=google_url,
        affiliation=_optional_text(payload.get("affiliation")),
        verified_email_domain=_optional_text(payload.get("verified_email_domain")),
        homepage_url=_optional_url(payload.get("homepage_url")),
        image_url=_optional_url(payload.get("image_url")),
        interests=tuple(_text_value(item) for item in _list(payload, "interests")),
        metrics=tuple(_metric(item) for item in _list(payload, "metrics")),
        citations_per_year=tuple(
            _year_count(item) for item in _list(payload, "citations_per_year")
        ),
        publications=tuple(
            _publication(item) for item in _list(payload, "publications")
        ),
        coauthors=tuple(_author_reference(item) for item in _list(payload, "coauthors")),
        start=start,
        page_size=page_size,
        has_more=_boolean(payload, "has_more"),
        fetched_at=datetime.now(UTC),
    )


def profile_article_from_payload(
    payload: dict[str, Any],
    *,
    author_id: str,
    citation_id: str,
    google_url: str,
) -> ProfileArticle:
    _kind(payload, "profile_article")
    fields: list[tuple[str, str]] = []
    for item in _list(payload, "fields"):
        value = _object(item)
        fields.append((_text(value, "name"), _text(value, "value")))
    return ProfileArticle(
        id=citation_id,
        author_id=author_id,
        title=_text(payload, "title"),
        detail_url=google_url,
        result_url=_optional_url(payload.get("result_url")),
        fields=tuple(fields),
        description=_optional_text(payload.get("description")),
        cited_by_count=_optional_int(payload.get("cited_by_count")),
        cited_by_url=_optional_url(payload.get("cited_by_url")),
        cluster_ids=tuple(_digits(item) for item in _list(payload, "cluster_ids")),
        citations_per_year=tuple(
            _year_count(item) for item in _list(payload, "citations_per_year")
        ),
        access_links=tuple(_access_link(item) for item in _list(payload, "access_links")),
        fetched_at=datetime.now(UTC),
    )


def citation_bundle_from_payload(
    payload: dict[str, Any],
    *,
    paper_id: str,
) -> CitationBundle:
    _kind(payload, "citation_bundle")
    formatted: list[tuple[str, str]] = []
    for item in _list(payload, "formatted"):
        value = _object(item)
        formatted.append((_text(value, "style"), _text(value, "text")))
    exports: list[tuple[CitationFormat, str]] = []
    for item in _list(payload, "exports"):
        value = _object(item)
        try:
            format = CitationFormat(_text(value, "format"))
        except ValueError as exc:
            raise ProtocolError("Scholar Chrome payload used an unknown citation format") from exc
        url = _url(value.get("url"))
        if urlsplit(url).hostname != "scholar.googleusercontent.com":
            raise ProtocolError("Scholar Chrome payload used an invalid citation export URL")
        exports.append((format, url))
    if not formatted or not exports:
        raise ProtocolError("Scholar Chrome payload omitted citation formats")
    return CitationBundle(
        paper_id=paper_id,
        formatted=tuple(formatted),
        export_links=tuple(exports),
        fetched_at=datetime.now(UTC),
    )


def citation_export_from_payload(
    payload: dict[str, Any],
    *,
    paper_id: str,
    format: CitationFormat,
    source_url: str,
) -> CitationExport:
    _kind(payload, "citation_export")
    content = _text(payload, "content", maximum=512_000)
    return CitationExport(
        paper_id=paper_id,
        format=format,
        content=content,
        source_url=source_url,
        fetched_at=datetime.now(UTC),
    )


def _paper(value: object, fallback_position: int) -> ScholarPaper:
    item = _object(value)
    identifier = _text(item, "id", maximum=128)
    try:
        kind = ResultKind(_text(item, "result_kind"))
    except ValueError as exc:
        raise ProtocolError("Scholar Chrome payload used an invalid result kind") from exc
    raw_position = _optional_int(item.get("position"))
    return ScholarPaper(
        id=identifier,
        kind=kind,
        title=_text(item, "title"),
        result_url=_optional_url(item.get("result_url")),
        google_url=f"https://scholar.google.com/scholar?q=info:{identifier}:scholar.google.com/",
        authors=tuple(_author_reference(author) for author in _list(item, "authors")),
        publication_info=_optional_text(item.get("publication_info")),
        year=_optional_int(item.get("year")),
        snippet=_optional_text(item.get("snippet")),
        cluster_id=_optional_digits(item.get("cluster_id")),
        cited_by_count=_optional_int(item.get("cited_by_count")),
        cited_by_url=_optional_url(item.get("cited_by_url")),
        related_url=_optional_url(item.get("related_url")),
        versions_count=_optional_int(item.get("versions_count")),
        versions_url=_optional_url(item.get("versions_url")),
        access_links=tuple(_access_link(link) for link in _list(item, "access_links")),
        cached_url=_optional_url(item.get("cached_url")),
        position=fallback_position if raw_position is None else raw_position,
    )


def _author_search_result(value: object) -> AuthorSearchResult:
    item = _object(value)
    return AuthorSearchResult(
        id=_text(item, "id", maximum=128),
        name=_text(item, "name"),
        profile_url=_url(item.get("profile_url")),
        affiliation=_optional_text(item.get("affiliation")),
        verified_email_domain=_optional_text(item.get("verified_email_domain")),
        interests=tuple(_text_value(value) for value in _list(item, "interests")),
        cited_by_count=_optional_int(item.get("cited_by_count")),
        image_url=_optional_url(item.get("image_url")),
    )


def _author_reference(value: object) -> AuthorReference:
    item = _object(value)
    return AuthorReference(
        name=_text(item, "name"),
        profile_id=_optional_text(item.get("profile_id")),
        profile_url=_optional_url(item.get("profile_url")),
    )


def _access_link(value: object) -> AccessLink:
    item = _object(value)
    return AccessLink(
        label=_text(item, "label"),
        url=_url(item.get("url")),
        source=_optional_text(item.get("source")),
        format=_optional_text(item.get("format")),
    )


def _metric(value: object) -> CitationMetric:
    item = _object(value)
    return CitationMetric(
        name=_text(item, "name"),
        all=_integer(item, "all"),
        recent=_integer(item, "recent"),
    )


def _year_count(value: object) -> YearCount:
    item = _object(value)
    return YearCount(year=_integer(item, "year"), count=_integer(item, "count"))


def _publication(value: object) -> ProfilePublication:
    item = _object(value)
    return ProfilePublication(
        id=_text(item, "id", maximum=160),
        title=_text(item, "title"),
        detail_url=_url(item.get("detail_url")),
        authors=_optional_text(item.get("authors")),
        publication=_optional_text(item.get("publication")),
        year=_optional_int(item.get("year")),
        cited_by_count=_optional_int(item.get("cited_by_count")),
        cited_by_url=_optional_url(item.get("cited_by_url")),
    )


def _kind(payload: dict[str, Any], expected: str) -> None:
    if payload.get("kind") != expected:
        raise ProtocolError(f"Scholar Chrome payload must be {expected}")


def _object(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ProtocolError("Scholar Chrome payload contained a non-object")
    return value


def _list(value: dict[str, Any], name: str) -> list[object]:
    items = value.get(name)
    if not isinstance(items, list) or len(items) > 200:
        raise ProtocolError(f"Scholar Chrome payload field {name} must be a bounded array")
    return items


def _text(value: dict[str, Any], name: str, *, maximum: int = 20_000) -> str:
    item = value.get(name)
    if not isinstance(item, str):
        raise ProtocolError(f"Scholar Chrome payload field {name} must be text")
    normalized = " ".join(item.split())
    if not normalized or len(normalized) > maximum:
        raise ProtocolError(f"Scholar Chrome payload field {name} is invalid")
    return normalized


def _text_value(value: object) -> str:
    if not isinstance(value, str):
        raise ProtocolError("Scholar Chrome payload contained non-text data")
    normalized = " ".join(value.split())
    if not normalized or len(normalized) > 20_000:
        raise ProtocolError("Scholar Chrome payload contained invalid text")
    return normalized


def _optional_text(value: object) -> str | None:
    if value is None:
        return None
    return _text_value(value)


def _integer(value: dict[str, Any], name: str) -> int:
    item = value.get(name)
    if isinstance(item, bool) or not isinstance(item, int) or item < 0:
        raise ProtocolError(f"Scholar Chrome payload field {name} must be an integer")
    return item


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ProtocolError("Scholar Chrome payload contained an invalid integer")
    return value


def _boolean(value: dict[str, Any], name: str) -> bool:
    item = value.get(name)
    if not isinstance(item, bool):
        raise ProtocolError(f"Scholar Chrome payload field {name} must be a boolean")
    return item


def _url(value: object) -> str:
    if not isinstance(value, str) or len(value) > 8_192:
        raise ProtocolError("Scholar Chrome payload contained an invalid URL")
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ProtocolError("Scholar Chrome payload contained an unsupported URL")
    return value


def _optional_url(value: object) -> str | None:
    if value is None:
        return None
    return _url(value)


def _digits(value: object) -> str:
    if not isinstance(value, str) or not value.isdigit():
        raise ProtocolError("Scholar Chrome payload contained a malformed numeric ID")
    return value


def _optional_digits(value: object) -> str | None:
    if value is None:
        return None
    return _digits(value)
