"""HTTP representation mapping kept separate from domain behavior."""

from __future__ import annotations

from datetime import datetime

from .models import (
    ArticleReference,
    ArticleResolution,
    NewsFeedPage,
    NewsItem,
    Publisher,
)


def feed_page_dict(page: NewsFeedPage) -> dict[str, object]:
    return {
        "object": "news.feed",
        "kind": page.kind,
        "title": page.title,
        "google_url": page.google_url,
        "language": page.language,
        "last_built_at": _datetime(page.last_built_at),
        "fetched_at": _datetime(page.fetched_at),
        "cached": page.cached,
        "data": [news_item_dict(item) for item in page.items],
        "pagination": {
            "total": page.total,
            "limit": page.limit,
            "offset": page.offset,
            "has_more": page.offset + len(page.items) < page.total,
        },
    }


def news_item_dict(item: NewsItem) -> dict[str, object]:
    return {
        "id": item.id,
        "object": "news.article",
        "title": item.title,
        "google_url": item.google_url,
        "resolved_url": item.resolved_url,
        "published_at": _datetime(item.published_at),
        "publisher": _publisher(item.publisher),
        "summary": item.summary,
        "image_url": item.image_url,
        "story_id": item.story_id,
        "story_url": item.story_url,
        "related": [_article_reference(value) for value in item.related],
    }


def resolution_dict(value: ArticleResolution) -> dict[str, object]:
    return {
        "id": value.article_id,
        "object": "news.article_resolution",
        "google_url": value.google_url,
        "publisher_url": value.publisher_url,
        "cached": value.cached,
    }


def _article_reference(value: ArticleReference) -> dict[str, object]:
    return {
        "id": value.id,
        "title": value.title,
        "google_url": value.google_url,
        "publisher": _publisher(value.publisher),
    }


def _publisher(value: Publisher | None) -> dict[str, object] | None:
    if value is None:
        return None
    return {"name": value.name, "url": value.url}


def _datetime(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat().replace("+00:00", "Z")
