"""Bounded, cached transport for public Google Scholar surfaces."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from http.client import HTTPMessage
import re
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
    AuthenticationRequiredError,
    HumanVerificationRequiredError,
    RateLimitError,
    UpstreamError,
)
from .models import (
    AuthorProfile,
    AuthorSearchPage,
    CitationBundle,
    CitationExport,
    CitationFormat,
    ProfileArticle,
    ScholarSearchPage,
)
from .protocol import (
    ORIGIN,
    parse_author_profile,
    parse_author_search_page,
    parse_citation_bundle,
    parse_profile_article,
    parse_search_page,
    raise_for_access_page,
)


_EXPORT_PATH = re.compile(r"^/scholar\.(?:bib|enw|ris|rfw)$")


@dataclass(frozen=True, slots=True)
class _CacheEntry:
    value: object
    stored_at: float


class GoogleScholarTransport:
    """Public Scholar transport with no cookies, account session, or PDF fetching."""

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
        document = self._request_bytes(url)
        value = parse_search_page(
            document,
            query=query,
            google_url=url,
            start=start,
            fetched_at=datetime.now(UTC),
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
        document = self._request_bytes(url)
        value = parse_author_search_page(
            document,
            query=query,
            google_url=url,
            fetched_at=datetime.now(UTC),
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
        document = self._request_bytes(url)
        value = parse_author_profile(
            document,
            author_id=author_id,
            google_url=url,
            start=start,
            page_size=page_size,
            fetched_at=datetime.now(UTC),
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
        document = self._request_bytes(url)
        value = parse_profile_article(
            document,
            author_id=author_id,
            citation_id=citation_id,
            google_url=url,
            fetched_at=datetime.now(UTC),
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
        document = self._request_bytes(url)
        value = parse_citation_bundle(
            document,
            paper_id=paper_id,
            fetched_at=datetime.now(UTC),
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
            raise UpstreamError(
                f"Google Scholar did not offer {format.value} export"
            ) from exc
        cached = self._cached(url, self.settings.export_cache_ttl_seconds)
        if isinstance(cached, CitationExport):
            return replace(cached, cached=True)
        document = self._request_bytes(url, allow_export=True)
        value = CitationExport(
            paper_id=bundle.paper_id,
            format=format,
            content=document.decode("utf-8", errors="replace"),
            source_url=url,
            fetched_at=datetime.now(UTC),
        )
        self._store(url, value)
        return value

    def clear_cache(self) -> None:
        with self._cache_lock:
            self._cache.clear()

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

    def _request_bytes(self, url: str, *, allow_export: bool = False) -> bytes:
        _validate_upstream_url(url, allow_export=allow_export)
        attempts = self.settings.retry_attempts + 1
        for attempt in range(attempts):
            self._wait_for_rate_slot()
            request = Request(
                url,
                headers={
                    "User-Agent": self.settings.user_agent,
                    "Accept": (
                        "text/html,application/xhtml+xml,application/x-bibtex,"
                        "text/plain;q=0.9,*/*;q=0.1"
                    ),
                    "Accept-Language": self.settings.language,
                },
                method="GET",
            )
            try:
                response = self._opener.open(  # type: ignore[attr-defined]
                    request,
                    timeout=self.settings.timeout_seconds,
                )
                try:
                    final_url = response.geturl()
                    _validate_upstream_url(final_url, allow_export=allow_export)
                    document = self._bounded_read(response)
                    if not allow_export:
                        raise_for_access_page(document)
                    return document
                finally:
                    response.close()
            except (AuthenticationRequiredError, HumanVerificationRequiredError):
                raise
            except HTTPError as exc:
                status = exc.code
                retry_after = _retry_after_seconds(exc.headers)
                body = exc.read(self.settings.max_response_bytes + 1)
                exc.close()
                if status in {403, 429} and body:
                    raise_for_access_page(body)
                if status == 429:
                    raise RateLimitError(
                        "Google Scholar rate limit was reached",
                        status=status,
                        retry_after_seconds=retry_after,
                    ) from exc
                if status not in {500, 502, 503, 504} or attempt + 1 >= attempts:
                    raise UpstreamError(
                        f"Google Scholar request failed with HTTP {status}",
                        status=status,
                        retry_after_seconds=retry_after,
                    ) from exc
                self._sleep(self._retry_delay(attempt, retry_after))
            except (URLError, TimeoutError, OSError) as exc:
                if attempt + 1 >= attempts:
                    raise UpstreamError("Could not reach Google Scholar") from exc
                self._sleep(self._retry_delay(attempt, None))
        raise AssertionError("unreachable retry state")

    def _bounded_read(self, response: object) -> bytes:
        document = response.read(self.settings.max_response_bytes + 1)  # type: ignore[attr-defined]
        if len(document) > self.settings.max_response_bytes:
            raise UpstreamError(
                "Google Scholar response exceeded the configured size limit"
            )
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
        if path not in {"/scholar", "/citations"}:
            raise ValueError("unsupported Google Scholar path")
        return f"{ORIGIN}{path}?{urlencode(params)}"

    def _build_opener(self):
        handlers: list[object] = [_ScholarRedirectHandler(), HTTPSHandler()]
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


class _ScholarRedirectHandler(HTTPRedirectHandler):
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
        hostname = urlsplit(target).hostname
        if hostname == "accounts.google.com":
            raise AuthenticationRequiredError(
                "Google Scholar redirected this surface to Google sign-in",
                status=code,
            )
        if hostname not in {
            "scholar.google.com",
            "scholar.googleusercontent.com",
        }:
            raise UpstreamError(
                "Google Scholar attempted a cross-origin redirect"
            )
        return super().redirect_request(  # type: ignore[arg-type]
            req,
            fp,
            code,
            msg,
            headers,
            target,
        )


def _validate_upstream_url(url: str, *, allow_export: bool) -> None:
    parsed = urlsplit(url)
    if parsed.scheme != "https":
        raise UpstreamError("Google Scholar attempted a non-HTTPS request")
    if (
        parsed.hostname == "scholar.google.com"
        and parsed.path in {"/scholar", "/citations"}
    ):
        return
    if (
        allow_export
        and parsed.hostname == "scholar.googleusercontent.com"
        and _EXPORT_PATH.fullmatch(parsed.path)
    ):
        return
    raise UpstreamError(
        "Google Scholar attempted an unsupported upstream request"
    )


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
