"""Stable public models independent of Google News wire formats."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Topic(StrEnum):
    WORLD = "WORLD"
    NATION = "NATION"
    BUSINESS = "BUSINESS"
    TECHNOLOGY = "TECHNOLOGY"
    ENTERTAINMENT = "ENTERTAINMENT"
    SPORTS = "SPORTS"
    SCIENCE = "SCIENCE"
    HEALTH = "HEALTH"


class FeedKind(StrEnum):
    TOP_STORIES = "top_stories"
    SEARCH = "search"
    TOPIC = "topic"
    PUBLICATION = "publication"
    LOCAL = "local"
    FULL_COVERAGE = "full_coverage"
    CUSTOM_TOPIC = "custom_topic"


@dataclass(frozen=True, slots=True)
class Edition:
    language: str
    country: str
    edition: str


@dataclass(frozen=True, slots=True)
class Publisher:
    name: str
    url: str | None = None


@dataclass(frozen=True, slots=True)
class ArticleReference:
    id: str
    title: str
    google_url: str
    publisher: Publisher | None = None


@dataclass(frozen=True, slots=True)
class NewsItem:
    id: str
    title: str
    google_url: str
    published_at: datetime | None
    publisher: Publisher | None
    summary: str | None = None
    image_url: str | None = None
    story_id: str | None = None
    story_url: str | None = None
    related: tuple[ArticleReference, ...] = ()
    resolved_url: str | None = None


@dataclass(frozen=True, slots=True)
class NewsFeed:
    kind: FeedKind
    title: str
    google_url: str
    language: str | None
    last_built_at: datetime | None
    fetched_at: datetime
    items: tuple[NewsItem, ...]
    cached: bool = False

    def page(self, *, limit: int, offset: int) -> "NewsFeedPage":
        return NewsFeedPage(
            kind=self.kind,
            title=self.title,
            google_url=self.google_url,
            language=self.language,
            last_built_at=self.last_built_at,
            fetched_at=self.fetched_at,
            items=self.items[offset : offset + limit],
            total=len(self.items),
            limit=limit,
            offset=offset,
            cached=self.cached,
        )


@dataclass(frozen=True, slots=True)
class NewsFeedPage:
    kind: FeedKind
    title: str
    google_url: str
    language: str | None
    last_built_at: datetime | None
    fetched_at: datetime
    items: tuple[NewsItem, ...]
    total: int
    limit: int
    offset: int
    cached: bool = False


@dataclass(frozen=True, slots=True)
class ArticleResolution:
    article_id: str
    google_url: str
    publisher_url: str
    cached: bool = False


@dataclass(frozen=True, slots=True)
class SearchRequest:
    query: str
    when: str | None = None
    after: str | None = None
    before: str | None = None
    exact_phrase: str | None = None
    any_terms: tuple[str, ...] = ()
    exclude_terms: tuple[str, ...] = ()
    sources: tuple[str, ...] = ()
    sites: tuple[str, ...] = ()
    exclude_sites: tuple[str, ...] = ()
    location: str | None = None
    limit: int = 100
    offset: int = 0
    sort: str = "feed"
    resolve_urls: bool = False
