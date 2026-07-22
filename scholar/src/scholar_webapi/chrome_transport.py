"""Google Scholar transport backed by a dedicated Chrome extension tab."""

from __future__ import annotations

from dataclasses import dataclass, replace
import re
import threading
import time
from typing import Callable
from urllib.parse import urlencode, urlsplit

from .chrome_bridge import ChromeBridge
from .chrome_payload import (
    author_profile_from_payload,
    author_search_from_payload,
    citation_bundle_from_payload,
    citation_export_from_payload,
    profile_article_from_payload,
    search_page_from_payload,
)
from .config import Settings
from .errors import UpstreamError
from .models import (
    AuthorProfile,
    AuthorSearchPage,
    CitationBundle,
    CitationExport,
    CitationFormat,
    ProfileArticle,
    ScholarSearchPage,
)


_ORIGIN = "https://scholar.google.com"
_EXPORT_PATH = re.compile(r"^/scholar\.(?:bib|enw|ris|rfw)$")


@dataclass(frozen=True, slots=True)
class _CacheEntry:
    value: object
    stored_at: float


class ChromeScholarTransport:
    """Navigate Scholar in Chrome while keeping cookies inside the browser."""

    def __init__(
        self,
        settings: Settings,
        *,
        bridge: ChromeBridge | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        settings.validate()
        if settings.chrome_bridge_token is None:
            raise UpstreamError("Scholar Chrome bridge token is not configured")
        self.settings = settings
        self._monotonic = monotonic
        self._sleep = sleep
        self._bridge = bridge or ChromeBridge(
            port=settings.chrome_bridge_port,
            token=settings.chrome_bridge_token,
            request_timeout_seconds=settings.chrome_bridge_timeout_seconds,
        )
        self._cache: dict[str, _CacheEntry] = {}
        self._cache_lock = threading.Lock()
        self._rate_lock = threading.Lock()
        self._last_request_at: float | None = None

    def search(
        self,
        params: dict[str, str],
        *,
        query: str,
        start: int,
    ) -> ScholarSearchPage:
        url = self._url("/scholar", params)
        cached = self._cached(url, self.settings.cache_ttl_seconds)
        if isinstance(cached, ScholarSearchPage):
            return replace(cached, cached=True)
        payload = self._request("search_page", url)
        value = search_page_from_payload(
            payload,
            query=query,
            google_url=url,
            start=start,
        )
        self._store(url, value)
        return value

    def search_authors(
        self,
        params: dict[str, str],
        *,
        query: str,
    ) -> AuthorSearchPage:
        url = self._url("/citations", params)
        cached = self._cached(url, self.settings.cache_ttl_seconds)
        if isinstance(cached, AuthorSearchPage):
            return replace(cached, cached=True)
        value = author_search_from_payload(
            self._request("author_search_page", url),
            query=query,
            google_url=url,
        )
        self._store(url, value)
        return value

    def author_profile(
        self,
        params: dict[str, str],
        *,
        author_id: str,
        start: int,
        page_size: int,
    ) -> AuthorProfile:
        url = self._url("/citations", params)
        cached = self._cached(url, self.settings.cache_ttl_seconds)
        if isinstance(cached, AuthorProfile):
            return replace(cached, cached=True)
        value = author_profile_from_payload(
            self._request("author_profile", url),
            author_id=author_id,
            google_url=url,
            start=start,
            page_size=page_size,
        )
        self._store(url, value)
        return value

    def profile_article(
        self,
        params: dict[str, str],
        *,
        author_id: str,
        citation_id: str,
    ) -> ProfileArticle:
        url = self._url("/citations", params)
        cached = self._cached(url, self.settings.cache_ttl_seconds)
        if isinstance(cached, ProfileArticle):
            return replace(cached, cached=True)
        value = profile_article_from_payload(
            self._request("profile_article", url),
            author_id=author_id,
            citation_id=citation_id,
            google_url=url,
        )
        self._store(url, value)
        return value

    def citation_bundle(
        self,
        params: dict[str, str],
        *,
        paper_id: str,
    ) -> CitationBundle:
        url = self._url("/scholar", params)
        cached = self._cached(url, self.settings.cache_ttl_seconds)
        if isinstance(cached, CitationBundle):
            return replace(cached, cached=True)
        value = citation_bundle_from_payload(
            self._request("citation_bundle", url),
            paper_id=paper_id,
        )
        self._store(url, value)
        return value

    def citation_export(
        self,
        bundle: CitationBundle,
        format: CitationFormat,
    ) -> CitationExport:
        links = dict(bundle.export_links)
        try:
            url = links[format]
        except KeyError as exc:
            raise UpstreamError(f"Google Scholar did not offer {format.value}") from exc
        _validate_browser_url(url, allow_export=True)
        cached = self._cached(url, self.settings.export_cache_ttl_seconds)
        if isinstance(cached, CitationExport):
            return replace(cached, cached=True)
        value = citation_export_from_payload(
            self._request("citation_export", url),
            paper_id=bundle.paper_id,
            format=format,
            source_url=url,
        )
        self._store(url, value)
        return value

    def _request(self, operation: str, url: str) -> dict[str, object]:
        _validate_browser_url(url, allow_export=operation == "citation_export")
        self._wait_for_rate_slot()
        return self._bridge.request(operation, url)

    def _cached(self, key: str, ttl_seconds: float) -> object | None:
        with self._cache_lock:
            entry = self._cache.get(key)
            if entry is None:
                return None
            if self._monotonic() - entry.stored_at >= ttl_seconds:
                self._cache.pop(key, None)
                return None
            return entry.value

    def _store(self, key: str, value: object) -> None:
        with self._cache_lock:
            self._cache[key] = _CacheEntry(value, self._monotonic())

    def _wait_for_rate_slot(self) -> None:
        minimum_interval = 60.0 / self.settings.requests_per_minute
        with self._rate_lock:
            now = self._monotonic()
            if self._last_request_at is not None:
                remaining = minimum_interval - (now - self._last_request_at)
                if remaining > 0:
                    self._sleep(remaining)
            self._last_request_at = self._monotonic()

    @staticmethod
    def _url(path: str, params: dict[str, str]) -> str:
        if path not in {"/scholar", "/citations"}:
            raise ValueError("unsupported Google Scholar path")
        return f"{_ORIGIN}{path}?{urlencode(params)}"


def _validate_browser_url(url: str, *, allow_export: bool) -> None:
    parsed = urlsplit(url)
    if parsed.scheme != "https":
        raise UpstreamError("Scholar Chrome bridge requires HTTPS")
    if parsed.hostname == "scholar.google.com" and parsed.path in {
        "/scholar",
        "/citations",
    }:
        return
    if (
        allow_export
        and parsed.hostname == "scholar.googleusercontent.com"
        and _EXPORT_PATH.fullmatch(parsed.path)
    ):
        return
    raise UpstreamError("Scholar Chrome bridge rejected an unsupported URL")
