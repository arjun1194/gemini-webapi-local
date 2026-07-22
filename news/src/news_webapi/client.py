"""High-level Google News use cases over the owned transport contract."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace
from datetime import UTC, date, datetime
import re
from urllib.parse import quote

from .config import Settings
from .errors import ValidationError
from .models import (
    ArticleResolution,
    FeedKind,
    NewsFeed,
    NewsFeedPage,
    NewsItem,
    SearchRequest,
    Topic,
)
from .query import build_search_query, local_query, publication_query
from .transport import GoogleNewsTransport


_OPAQUE_RESOURCE_ID = re.compile(r"^[A-Za-z0-9_-]{8,2048}$")


class NewsClient:
    """Typed, read-only client for Google News public feeds."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        transport: GoogleNewsTransport | None = None,
    ) -> None:
        self.settings = settings or Settings.from_env()
        self.settings.validate()
        self.transport = transport or GoogleNewsTransport(self.settings)

    @property
    def topics(self) -> tuple[Topic, ...]:
        return tuple(Topic)

    def top_stories(
        self,
        *,
        limit: int = 100,
        offset: int = 0,
        sort: str = "feed",
        resolve_urls: bool = False,
    ) -> NewsFeedPage:
        feed = self._feed("/rss", kind=FeedKind.TOP_STORIES)
        return self._page(
            feed,
            limit=limit,
            offset=offset,
            sort=sort,
            resolve_urls=resolve_urls,
        )

    def search(
        self,
        query: str,
        *,
        exact_phrase: str | None = None,
        any_terms: Iterable[str] = (),
        exclude_terms: Iterable[str] = (),
        sources: Iterable[str] = (),
        sites: Iterable[str] = (),
        exclude_sites: Iterable[str] = (),
        location: str | None = None,
        when: str | None = None,
        after: date | str | None = None,
        before: date | str | None = None,
        limit: int = 100,
        offset: int = 0,
        sort: str = "feed",
        resolve_urls: bool = False,
    ) -> NewsFeedPage:
        rendered = build_search_query(
            query,
            exact_phrase=exact_phrase,
            any_terms=any_terms,
            exclude_terms=exclude_terms,
            sources=sources,
            sites=sites,
            exclude_sites=exclude_sites,
            location=location,
            when=when,
            after=after,
            before=before,
        )
        feed = self._feed(
            "/rss/search",
            kind=FeedKind.SEARCH,
            extra_params={"q": rendered},
        )
        return self._page(
            feed,
            limit=limit,
            offset=offset,
            sort=sort,
            resolve_urls=resolve_urls,
        )

    def batch_search(self, requests: Iterable[SearchRequest]) -> tuple[NewsFeedPage, ...]:
        values = tuple(requests)
        if not values:
            raise ValidationError("batch search requires at least one request")
        if len(values) > self.settings.max_batch_size:
            raise ValidationError(
                f"batch search accepts at most {self.settings.max_batch_size} requests"
            )
        return tuple(
            self.search(
                request.query,
                when=request.when,
                after=request.after,
                before=request.before,
                exact_phrase=request.exact_phrase,
                any_terms=request.any_terms,
                exclude_terms=request.exclude_terms,
                sources=request.sources,
                sites=request.sites,
                exclude_sites=request.exclude_sites,
                location=request.location,
                limit=request.limit,
                offset=request.offset,
                sort=request.sort,
                resolve_urls=request.resolve_urls,
            )
            for request in values
        )

    def topic(
        self,
        topic: Topic | str,
        *,
        limit: int = 100,
        offset: int = 0,
        sort: str = "feed",
        resolve_urls: bool = False,
    ) -> NewsFeedPage:
        try:
            normalized = Topic(str(topic).upper())
        except ValueError as exc:
            raise ValidationError(
                "topic must be WORLD, NATION, BUSINESS, TECHNOLOGY, "
                "ENTERTAINMENT, SPORTS, SCIENCE, or HEALTH"
            ) from exc
        feed = self._feed(
            f"/rss/headlines/section/topic/{normalized.value}",
            kind=FeedKind.TOPIC,
        )
        return self._page(
            feed,
            limit=limit,
            offset=offset,
            sort=sort,
            resolve_urls=resolve_urls,
        )

    def custom_topic(
        self,
        topic_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
        sort: str = "feed",
        resolve_urls: bool = False,
    ) -> NewsFeedPage:
        identifier = _resource_id("topic", topic_id)
        feed = self._feed(
            f"/rss/topics/{quote(identifier, safe='')}",
            kind=FeedKind.CUSTOM_TOPIC,
        )
        return self._page(
            feed,
            limit=limit,
            offset=offset,
            sort=sort,
            resolve_urls=resolve_urls,
        )

    def publication(
        self,
        identifier: str,
        *,
        by: str = "auto",
        limit: int = 100,
        offset: int = 0,
        sort: str = "feed",
        resolve_urls: bool = False,
    ) -> NewsFeedPage:
        query = publication_query(identifier, by=by)
        feed = self._feed(
            "/rss/search",
            kind=FeedKind.PUBLICATION,
            extra_params={"q": query},
        )
        return self._page(
            feed,
            limit=limit,
            offset=offset,
            sort=sort,
            resolve_urls=resolve_urls,
        )

    def publication_by_id(
        self,
        publication_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
        sort: str = "feed",
        resolve_urls: bool = False,
    ) -> NewsFeedPage:
        identifier = _resource_id("publication", publication_id)
        feed = self._feed(
            f"/rss/publications/{quote(identifier, safe='')}",
            kind=FeedKind.PUBLICATION,
        )
        return self._page(
            feed,
            limit=limit,
            offset=offset,
            sort=sort,
            resolve_urls=resolve_urls,
        )

    def local(
        self,
        location: str,
        *,
        query: str | None = None,
        limit: int = 100,
        offset: int = 0,
        sort: str = "feed",
        resolve_urls: bool = False,
    ) -> NewsFeedPage:
        rendered = local_query(location, query=query)
        feed = self._feed(
            "/rss/search",
            kind=FeedKind.LOCAL,
            extra_params={"q": rendered},
        )
        return self._page(
            feed,
            limit=limit,
            offset=offset,
            sort=sort,
            resolve_urls=resolve_urls,
        )

    def full_coverage(
        self,
        story_id: str,
        *,
        limit: int = 100,
        offset: int = 0,
        sort: str = "feed",
        resolve_urls: bool = False,
    ) -> NewsFeedPage:
        identifier = _resource_id("story", story_id)
        feed = self._feed(
            f"/rss/stories/{quote(identifier, safe='')}",
            kind=FeedKind.FULL_COVERAGE,
        )
        return self._page(
            feed,
            limit=limit,
            offset=offset,
            sort=sort,
            resolve_urls=resolve_urls,
        )

    def resolve_article(self, article: str) -> ArticleResolution:
        return self.transport.resolve_article(article)

    def resolve_articles(self, articles: Iterable[str]) -> tuple[ArticleResolution, ...]:
        values = tuple(articles)
        if not values:
            raise ValidationError("article resolution requires at least one article")
        if len(values) > self.settings.max_batch_size:
            raise ValidationError(
                f"article resolution accepts at most {self.settings.max_batch_size} URLs"
            )
        return tuple(self.resolve_article(value) for value in values)

    def _feed(
        self,
        path: str,
        *,
        kind: FeedKind,
        extra_params: dict[str, str] | None = None,
    ) -> NewsFeed:
        locale = self.settings.locale
        params = {
            "hl": locale.language,
            "gl": locale.country,
            "ceid": locale.edition,
        }
        params.update(extra_params or {})
        return self.transport.fetch_feed(path, params=params, kind=kind)

    def _page(
        self,
        feed: NewsFeed,
        *,
        limit: int,
        offset: int,
        sort: str,
        resolve_urls: bool,
    ) -> NewsFeedPage:
        limit, offset = _pagination(limit, offset)
        items = feed.items
        if sort == "published_at":
            items = tuple(sorted(items, key=_published_sort_key, reverse=True))
        elif sort != "feed":
            raise ValidationError("sort must be feed or published_at")
        page = replace(feed, items=items).page(limit=limit, offset=offset)
        if not resolve_urls:
            return page
        return replace(
            page,
            items=tuple(self._with_resolved_url(item) for item in page.items),
        )

    def _with_resolved_url(self, item: NewsItem) -> NewsItem:
        resolution = self.resolve_article(item.google_url)
        return replace(item, resolved_url=resolution.publisher_url)


def _pagination(limit: int, offset: int) -> tuple[int, int]:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise ValidationError("limit must be an integer from 1 through 100")
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= 99:
        raise ValidationError("offset must be an integer from 0 through 99")
    return limit, offset


def _resource_id(name: str, value: str) -> str:
    if not isinstance(value, str) or not _OPAQUE_RESOURCE_ID.fullmatch(value):
        raise ValidationError(f"{name}_id is malformed")
    return value


def _published_sort_key(item: NewsItem) -> datetime:
    return item.published_at or datetime.min.replace(tzinfo=UTC)
