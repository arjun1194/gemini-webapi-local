"""HTTP and MCP representation mapping kept separate from domain behavior."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from enum import Enum
from typing import Any

from .models import (
    AuthorProfile,
    AuthorSearchPage,
    CitationBundle,
    CitationExport,
    ProfileArticle,
    ScholarSearchPage,
)


def search_page_dict(page: ScholarSearchPage) -> dict[str, object]:
    return {
        "object": "scholar.search_page",
        "query": page.query,
        "google_url": page.google_url,
        "fetched_at": _datetime(page.fetched_at),
        "cached": page.cached,
        "data": [_convert(item) for item in page.items],
        "pagination": {
            "start": page.start,
            "page_size": page.page_size,
            "estimated_total": page.estimated_total,
            "next_start": page.next_start,
            "has_more": page.next_start is not None,
        },
    }


def author_search_page_dict(page: AuthorSearchPage) -> dict[str, object]:
    return {
        "object": "scholar.author_search_page",
        "query": page.query,
        "google_url": page.google_url,
        "fetched_at": _datetime(page.fetched_at),
        "cached": page.cached,
        "data": [_convert(item) for item in page.items],
        "pagination": {
            "next_token": page.next_token,
            "has_more": page.next_token is not None,
        },
    }


def author_profile_dict(profile: AuthorProfile) -> dict[str, object]:
    value = _convert(profile)
    assert isinstance(value, dict)
    value["object"] = "scholar.author_profile"
    return value


def profile_article_dict(article: ProfileArticle) -> dict[str, object]:
    value = _convert(article)
    assert isinstance(value, dict)
    value["object"] = "scholar.profile_article"
    value["fields"] = {name: text for name, text in article.fields}
    return value


def citation_bundle_dict(bundle: CitationBundle) -> dict[str, object]:
    return {
        "object": "scholar.citation_bundle",
        "paper_id": bundle.paper_id,
        "formatted": dict(bundle.formatted),
        "export_links": {
            format.value: url for format, url in bundle.export_links
        },
        "fetched_at": _datetime(bundle.fetched_at),
        "cached": bundle.cached,
    }


def citation_export_dict(value: CitationExport) -> dict[str, object]:
    return {
        "object": "scholar.citation_export",
        "paper_id": value.paper_id,
        "format": value.format.value,
        "content": value.content,
        "source_url": value.source_url,
        "fetched_at": _datetime(value.fetched_at),
        "cached": value.cached,
    }


def paper_dict(value: object) -> dict[str, object]:
    result = _convert(value)
    assert isinstance(result, dict)
    result["object"] = "scholar.paper"
    return result


def _convert(value: Any) -> Any:
    if isinstance(value, datetime):
        return _datetime(value)
    if isinstance(value, Enum):
        return value.value
    if hasattr(value, "__dataclass_fields__"):
        return {name: _convert(item) for name, item in asdict(value).items()}
    if isinstance(value, dict):
        return {str(name): _convert(item) for name, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [_convert(item) for item in value]
    return value


def _datetime(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")
