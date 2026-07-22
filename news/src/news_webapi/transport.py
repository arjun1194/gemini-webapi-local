"""Bounded, cached HTTP transport for public Google News surfaces."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from http.client import HTTPMessage
import threading
import time
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import (
    HTTPRedirectHandler,
    HTTPSHandler,
    ProxyHandler,
    Request,
    build_opener,
)

from .config import Settings
from .errors import (
    ArticleResolutionError,
    ProtocolError,
    RateLimitError,
    UpstreamError,
)
from .models import ArticleResolution, FeedKind, NewsFeed
from .protocol import (
    ARTICLE_RESOLUTION_PATH,
    ARTICLE_RESOLUTION_RPC,
    build_resolution_form,
    decode_legacy_article_id,
    extract_article_id,
    extract_resolution_parameters,
    google_article_url,
    parse_resolution_response,
    parse_rss_feed,
)


ORIGIN = "https://news.google.com"
_USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)


@dataclass(frozen=True, slots=True)
class _CacheEntry:
    value: object
    stored_at: float


class GoogleNewsTransport:
    """Public feed transport; it never sends cookies or fetches publisher pages."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        opener: object | None = None,
    ) -> None:
        self.settings = settings or Settings.from_env()
        self.settings.validate()
        self._monotonic = monotonic
        self._sleep = sleep
        self._opener = opener or self._build_opener()
        self._feed_cache: dict[str, _CacheEntry] = {}
        self._resolution_cache: dict[str, _CacheEntry] = {}
        self._cache_lock = threading.Lock()
        self._rate_lock = threading.Lock()
        self._last_request_at: float | None = None

    def fetch_feed(
        self,
        path: str,
        *,
        params: dict[str, str],
        kind: FeedKind,
    ) -> NewsFeed:
        url = self._url(path, params)
        cached = self._cached_feed(url)
        if cached is not None:
            return replace(cached, cached=True)
        document = self._request_bytes(
            url,
            headers={"Accept": "application/rss+xml, application/xml;q=0.9, */*;q=0.1"},
        )
        feed = parse_rss_feed(
            document,
            kind=kind,
            google_url=url,
            fetched_at=datetime.now(UTC),
        )
        with self._cache_lock:
            self._feed_cache[url] = _CacheEntry(feed, self._monotonic())
        return feed

    def resolve_article(self, value: str) -> ArticleResolution:
        article_id = extract_article_id(value)
        google_url = google_article_url(article_id, self.settings.locale)
        cached = self._cached_resolution(article_id)
        if cached is not None:
            return ArticleResolution(article_id, google_url, cached, cached=True)
        publisher_url = decode_legacy_article_id(article_id)
        if publisher_url is None:
            publisher_url = self._resolve_current_article(article_id, google_url)
        with self._cache_lock:
            self._resolution_cache[article_id] = _CacheEntry(
                publisher_url,
                self._monotonic(),
            )
        return ArticleResolution(article_id, google_url, publisher_url)

    def clear_cache(self) -> None:
        with self._cache_lock:
            self._feed_cache.clear()
            self._resolution_cache.clear()

    def _resolve_current_article(self, article_id: str, google_url: str) -> str:
        page = self._request_bytes(
            google_url,
            headers={"Accept": "text/html,application/xhtml+xml"},
        ).decode("utf-8", errors="replace")
        parameters = extract_resolution_parameters(
            page,
            expected_article_id=article_id,
        )
        query = urlencode({"rpcids": ARTICLE_RESOLUTION_RPC})
        form = build_resolution_form(parameters, locale=self.settings.locale)
        response = self._request_bytes(
            f"{ORIGIN}{ARTICLE_RESOLUTION_PATH}?{query}",
            method="POST",
            data=urlencode(form).encode("utf-8"),
            headers={
                "Accept": "*/*",
                "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8",
                "Origin": ORIGIN,
                "Referer": f"{ORIGIN}/",
                "X-Same-Domain": "1",
            },
        )
        try:
            return parse_resolution_response(response)
        except ProtocolError as exc:
            raise ArticleResolutionError(
                "Google News did not return a publisher URL"
            ) from exc

    def _cached_feed(self, key: str) -> NewsFeed | None:
        with self._cache_lock:
            entry = self._feed_cache.get(key)
            if entry is None:
                return None
            if self._monotonic() - entry.stored_at >= self.settings.cache_ttl_seconds:
                self._feed_cache.pop(key, None)
                return None
            assert isinstance(entry.value, NewsFeed)
            return entry.value

    def _cached_resolution(self, article_id: str) -> str | None:
        with self._cache_lock:
            entry = self._resolution_cache.get(article_id)
            if entry is None:
                return None
            if (
                self._monotonic() - entry.stored_at
                >= self.settings.resolution_cache_ttl_seconds
            ):
                self._resolution_cache.pop(article_id, None)
                return None
            assert isinstance(entry.value, str)
            return entry.value

    def _request_bytes(
        self,
        url: str,
        *,
        method: str = "GET",
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> bytes:
        _validate_upstream_url(url)
        request_headers = {"User-Agent": _USER_AGENT}
        request_headers.update(headers or {})
        attempts = self.settings.retry_attempts + 1
        for attempt in range(attempts):
            self._wait_for_rate_slot()
            request = Request(
                url,
                data=data,
                headers=request_headers,
                method=method,
            )
            try:
                response = self._opener.open(  # type: ignore[attr-defined]
                    request,
                    timeout=self.settings.timeout_seconds,
                )
                try:
                    return self._bounded_read(response)
                finally:
                    response.close()
            except HTTPError as exc:
                status = exc.code
                retry_after = _retry_after_seconds(exc.headers)
                exc.close()
                if status == 429 and attempt + 1 >= attempts:
                    raise RateLimitError(
                        "Google News rate limit was reached",
                        status=status,
                        retry_after_seconds=retry_after,
                    ) from exc
                if status not in {429, 500, 502, 503, 504} or attempt + 1 >= attempts:
                    raise UpstreamError(
                        f"Google News request failed with HTTP {status}",
                        status=status,
                        retry_after_seconds=retry_after,
                    ) from exc
                self._sleep(self._retry_delay(attempt, retry_after))
            except (URLError, TimeoutError, OSError) as exc:
                if attempt + 1 >= attempts:
                    raise UpstreamError("Could not reach Google News") from exc
                self._sleep(self._retry_delay(attempt, None))
        raise AssertionError("unreachable retry state")

    def _bounded_read(self, response: object) -> bytes:
        document = response.read(self.settings.max_response_bytes + 1)  # type: ignore[attr-defined]
        if len(document) > self.settings.max_response_bytes:
            raise UpstreamError("Google News response exceeded the configured size limit")
        return document

    def _wait_for_rate_slot(self) -> None:
        minimum_interval = 60.0 / self.settings.requests_per_minute
        with self._rate_lock:
            now = self._monotonic()
            if self._last_request_at is not None:
                remaining = minimum_interval - (now - self._last_request_at)
                if remaining > 0:
                    self._sleep(remaining)
                    now = self._monotonic()
            self._last_request_at = now

    def _retry_delay(self, attempt: int, retry_after: float | None) -> float:
        if retry_after is not None:
            return min(max(retry_after, 0.0), 60.0)
        return min(self.settings.retry_backoff_seconds * (2**attempt), 10.0)

    def _url(self, path: str, params: dict[str, str]) -> str:
        if not path.startswith("/") or path.startswith("//"):
            raise ValueError("Google News path must be origin-relative")
        if any(character in path for character in ("\r", "\n", "?", "#")):
            raise ValueError("Google News path contains unsupported characters")
        return f"{ORIGIN}{path}?{urlencode(params)}"

    def _build_opener(self):
        handlers: list[object] = [_NewsRedirectHandler(), HTTPSHandler()]
        if self.settings.proxy_url:
            handlers.insert(
                0,
                ProxyHandler(
                    {
                        "http": self.settings.proxy_url,
                        "https": self.settings.proxy_url,
                    }
                ),
            )
        return build_opener(*handlers)


class _NewsRedirectHandler(HTTPRedirectHandler):
    def redirect_request(
        self,
        req: Request,
        fp: object,
        code: int,
        msg: str,
        headers: object,
        newurl: str,
    ) -> Request | None:
        target = urljoin(req.full_url, newurl)
        _validate_upstream_url(target)
        return super().redirect_request(req, fp, code, msg, headers, target)  # type: ignore[arg-type]


def _validate_upstream_url(url: str) -> None:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != "news.google.com":
        raise UpstreamError("Google News attempted a cross-origin request")


def _retry_after_seconds(headers: HTTPMessage | None) -> float | None:
    if headers is None:
        return None
    raw = headers.get("Retry-After")
    if not raw:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        try:
            target = parsedate_to_datetime(raw)
        except (TypeError, ValueError, OverflowError):
            return None
        if target.tzinfo is None:
            target = target.replace(tzinfo=UTC)
        return max(0.0, (target - datetime.now(UTC)).total_seconds())
