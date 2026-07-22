"""Localhost HTTP delivery boundary for the Google News use cases."""

from __future__ import annotations

from collections.abc import Callable
import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import socket
import threading
import time
from urllib.parse import parse_qs, unquote, urlsplit

from .client import NewsClient
from .config import Settings
from .errors import (
    ArticleResolutionError,
    NewsWebError,
    ProtocolError,
    RateLimitError,
    UpstreamError,
    ValidationError,
)
from .models import SearchRequest, Topic
from .openapi import openapi_document
from .serialization import feed_page_dict, resolution_dict


_NAMED_TOPIC = re.compile(r"^/v1/topics/(?P<topic>[A-Za-z]+)$")
_CUSTOM_TOPIC = re.compile(r"^/v1/custom-topics/(?P<topic_id>[A-Za-z0-9_-]+)$")
_PUBLICATION = re.compile(
    r"^/v1/publications/(?P<publication_id>[A-Za-z0-9_-]+)$"
)
_STORY = re.compile(r"^/v1/stories/(?P<story_id>[A-Za-z0-9_-]+)$")
_ARTICLE_RESOLUTION = re.compile(
    r"^/v1/articles/(?P<article_id>[A-Za-z0-9_-]+)/resolve$"
)
_MAX_JSON_BYTES = 1024 * 1024


class NewsAPIHandler(BaseHTTPRequestHandler):
    server_version = "GoogleNewsWebLocal/0.1"
    protocol_version = "HTTP/1.1"

    @property
    def api_server(self) -> "NewsAPIServer":
        return self.server  # type: ignore[return-value]

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        path = parsed.path
        if path == "/health":
            self._json(
                HTTPStatus.OK,
                {
                    "status": "ok",
                    "service": "google-news-webapi-local",
                    "upstream": "not_probed",
                    "unofficial": True,
                    "account_session_used": False,
                },
            )
            return
        if path == "/openapi.json":
            self._json(HTTPStatus.OK, openapi_document(self.api_server.settings))
            return
        if not self._authorized():
            return
        query = parse_qs(parsed.query, keep_blank_values=True)
        try:
            if path == "/v1/capabilities":
                self._json(HTTPStatus.OK, self._capabilities())
                return
            if path == "/v1/editions":
                locale = self.api_server.settings.locale
                self._json(
                    HTTPStatus.OK,
                    {
                        "object": "list",
                        "data": [
                            {
                                "language": locale.language,
                                "country": locale.country,
                                "edition": locale.edition,
                                "active": True,
                            }
                        ],
                        "note": (
                            "Any valid Google News hl/gl/ceid edition can be selected "
                            "through NEWS_WEB_LANGUAGE, NEWS_WEB_COUNTRY, and NEWS_WEB_EDITION."
                        ),
                    },
                )
                return
            if path == "/v1/topics":
                self._json(
                    HTTPStatus.OK,
                    {
                        "object": "list",
                        "data": [
                            {"id": topic.value, "object": "news.topic"}
                            for topic in Topic
                        ],
                    },
                )
                return
            if path == "/v1/top-stories":
                page = self.api_server.client.top_stories(**_page_options(query))
                self._json(HTTPStatus.OK, feed_page_dict(page))
                return
            if path == "/v1/search":
                page = self.api_server.client.search(
                    _required(query, "q"),
                    exact_phrase=_optional(query, "exact_phrase"),
                    any_terms=_many(query, "any"),
                    exclude_terms=_many(query, "exclude"),
                    sources=_many(query, "source"),
                    sites=_many(query, "site"),
                    exclude_sites=_many(query, "exclude_site"),
                    location=_optional(query, "location"),
                    when=_optional(query, "when"),
                    after=_optional(query, "after"),
                    before=_optional(query, "before"),
                    **_page_options(query),
                )
                self._json(HTTPStatus.OK, feed_page_dict(page))
                return
            if path == "/v1/local":
                page = self.api_server.client.local(
                    _required(query, "location"),
                    query=_optional(query, "q"),
                    **_page_options(query),
                )
                self._json(HTTPStatus.OK, feed_page_dict(page))
                return
            if path == "/v1/publications":
                name = _optional(query, "name")
                domain = _optional(query, "domain")
                if bool(name) == bool(domain):
                    raise ValidationError("provide exactly one of name or domain")
                page = self.api_server.client.publication(
                    name or domain or "",
                    by="name" if name else "domain",
                    **_page_options(query),
                )
                self._json(HTTPStatus.OK, feed_page_dict(page))
                return
            named_topic = _NAMED_TOPIC.fullmatch(path)
            custom_topic = _CUSTOM_TOPIC.fullmatch(path)
            publication = _PUBLICATION.fullmatch(path)
            story = _STORY.fullmatch(path)
            article = _ARTICLE_RESOLUTION.fullmatch(path)
            if named_topic:
                page = self.api_server.client.topic(
                    unquote(named_topic.group("topic")),
                    **_page_options(query),
                )
                self._json(HTTPStatus.OK, feed_page_dict(page))
                return
            if custom_topic:
                page = self.api_server.client.custom_topic(
                    custom_topic.group("topic_id"),
                    **_page_options(query),
                )
                self._json(HTTPStatus.OK, feed_page_dict(page))
                return
            if publication:
                page = self.api_server.client.publication_by_id(
                    publication.group("publication_id"),
                    **_page_options(query),
                )
                self._json(HTTPStatus.OK, feed_page_dict(page))
                return
            if story:
                page = self.api_server.client.full_coverage(
                    story.group("story_id"),
                    **_page_options(query),
                )
                self._json(HTTPStatus.OK, feed_page_dict(page))
                return
            if article:
                resolution = self.api_server.client.resolve_article(
                    article.group("article_id")
                )
                self._json(HTTPStatus.OK, resolution_dict(resolution))
                return
            self._error(HTTPStatus.NOT_FOUND, "route_not_found", "Route not found")
        except Exception as exc:
            self._handle_error(exc)

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        if not self._authorized():
            return
        try:
            body = self._read_json_body()
            if path == "/v1/search:batch":
                if not isinstance(body, dict) or not isinstance(body.get("requests"), list):
                    raise ValidationError("body.requests must be an array")
                requests = tuple(_search_request(value) for value in body["requests"])
                pages = self.api_server.client.batch_search(requests)
                self._json(
                    HTTPStatus.OK,
                    {
                        "object": "list",
                        "data": [feed_page_dict(page) for page in pages],
                    },
                )
                return
            if path == "/v1/articles:resolve":
                if not isinstance(body, dict) or not isinstance(body.get("articles"), list):
                    raise ValidationError("body.articles must be an array")
                if not all(isinstance(value, str) for value in body["articles"]):
                    raise ValidationError("every article must be a string")
                resolutions = self.api_server.client.resolve_articles(body["articles"])
                self._json(
                    HTTPStatus.OK,
                    {
                        "object": "list",
                        "data": [resolution_dict(value) for value in resolutions],
                    },
                )
                return
            self._error(HTTPStatus.NOT_FOUND, "route_not_found", "Route not found")
        except Exception as exc:
            self._handle_error(exc)

    def _capabilities(self) -> dict[str, object]:
        return {
            "object": "news.capabilities",
            "public_feeds": True,
            "top_stories": True,
            "keyword_and_advanced_search": True,
            "relative_and_absolute_date_filters": True,
            "named_topics": [topic.value for topic in Topic],
            "opaque_custom_topics": True,
            "publications_by_name_domain_or_id": True,
            "local_search": True,
            "full_coverage": True,
            "story_clustering": True,
            "publisher_url_resolution": True,
            "batch_search_and_resolution": True,
            "cache": True,
            "account_personalization": False,
            "account_mutations": False,
            "publisher_content_fetching": False,
        }

    def _authorized(self) -> bool:
        expected = self.api_server.settings.local_api_key
        if not expected:
            return True
        authorization = self.headers.get("Authorization", "")
        bearer = authorization.removeprefix("Bearer ") if authorization.startswith("Bearer ") else ""
        supplied = bearer or self.headers.get("x-api-key", "")
        if supplied and hmac.compare_digest(supplied, expected):
            return True
        self._error(HTTPStatus.UNAUTHORIZED, "invalid_api_key", "Invalid local API key")
        return False

    def _read_json_body(self) -> object:
        content_type = self.headers.get_content_type()
        if content_type != "application/json":
            raise ValidationError("Content-Type must be application/json")
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise ValidationError("Content-Length is required")
        try:
            length = int(raw_length)
        except ValueError as exc:
            raise ValidationError("Content-Length is invalid") from exc
        if length < 0 or length > _MAX_JSON_BYTES:
            raise ValidationError("JSON request body is too large")
        try:
            return json.loads(self.rfile.read(length))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValidationError("Request body is not valid JSON") from exc

    def _handle_error(self, exc: Exception) -> None:
        if isinstance(exc, ValidationError):
            self._error(HTTPStatus.BAD_REQUEST, "invalid_request_error", str(exc))
        elif isinstance(exc, RateLimitError):
            headers = None
            if exc.retry_after_seconds is not None:
                headers = {"Retry-After": str(max(0, int(exc.retry_after_seconds)))}
            self._error(
                HTTPStatus.TOO_MANY_REQUESTS,
                "upstream_rate_limit",
                str(exc),
                headers=headers,
            )
        elif isinstance(exc, UpstreamError):
            status = HTTPStatus.BAD_GATEWAY
            if exc.status == 404:
                status = HTTPStatus.NOT_FOUND
            self._error(status, "upstream_error", str(exc))
        elif isinstance(exc, ArticleResolutionError):
            self._error(HTTPStatus.BAD_GATEWAY, "article_resolution_failed", str(exc))
        elif isinstance(exc, ProtocolError):
            self._error(
                HTTPStatus.BAD_GATEWAY,
                "upstream_protocol_changed",
                str(exc),
            )
        elif isinstance(exc, NewsWebError):
            self._error(HTTPStatus.BAD_GATEWAY, "news_web_error", str(exc))
        elif isinstance(exc, (BrokenPipeError, ConnectionResetError)):
            return
        else:
            self._error(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                "internal_error",
                "Unexpected local server error",
            )

    def _json(
        self,
        status: HTTPStatus,
        body: object,
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        encoded = json.dumps(
            body,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Cache-Control", "no-store")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(encoded)

    def _error(
        self,
        status: HTTPStatus,
        kind: str,
        message: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        self._json(
            status,
            {"error": {"message": message, "type": kind, "code": kind}},
            headers=headers,
        )

    def log_message(self, format: str, *args: object) -> None:
        status = args[1] if len(args) > 1 else "-"
        print(
            f"[{self.log_date_time_string()}] "
            f"{self.command} {urlsplit(self.path).path} {status}"
        )


class NewsAPIServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, settings: Settings, client: NewsClient | None = None) -> None:
        settings.validate()
        self.settings = settings
        self.client = client or NewsClient(settings)
        if settings.host == "::1":
            self.address_family = socket.AF_INET6
        super().__init__((settings.host, settings.port), NewsAPIHandler)


def serve(settings: Settings | None = None, *, parent_pid: int | None = None) -> None:
    settings = settings or Settings.from_env()
    server = NewsAPIServer(settings)
    print(
        f"Unofficial Google News API listening on http://{settings.host}:{settings.port} "
        "(personal/local use only)"
    )
    if parent_pid is not None:
        threading.Thread(
            target=_shutdown_when_parent_exits,
            args=(server, parent_pid),
            name="news-parent-monitor",
            daemon=True,
        ).start()
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def _page_options(query: dict[str, list[str]]) -> dict[str, object]:
    return {
        "limit": _integer(query, "limit", default=100),
        "offset": _integer(query, "offset", default=0),
        "sort": _optional(query, "sort") or "feed",
        "resolve_urls": _boolean(query, "resolve_urls", default=False),
    }


def _required(query: dict[str, list[str]], name: str) -> str:
    value = _optional(query, name)
    if value is None:
        raise ValidationError(f"{name} is required")
    return value


def _optional(query: dict[str, list[str]], name: str) -> str | None:
    values = query.get(name)
    if not values:
        return None
    if len(values) != 1:
        raise ValidationError(f"{name} must be provided once")
    value = values[0].strip()
    return value or None


def _many(query: dict[str, list[str]], name: str) -> tuple[str, ...]:
    values = query.get(name, [])
    return tuple(value.strip() for value in values if value.strip())


def _integer(query: dict[str, list[str]], name: str, *, default: int) -> int:
    raw = _optional(query, name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValidationError(f"{name} must be an integer") from exc


def _boolean(query: dict[str, list[str]], name: str, *, default: bool) -> bool:
    raw = _optional(query, name)
    if raw is None:
        return default
    if raw.lower() in {"true", "1"}:
        return True
    if raw.lower() in {"false", "0"}:
        return False
    raise ValidationError(f"{name} must be true or false")


def _search_request(value: object) -> SearchRequest:
    if not isinstance(value, dict):
        raise ValidationError("each batch search request must be an object")
    allowed = {
        "query",
        "when",
        "after",
        "before",
        "exact_phrase",
        "any_terms",
        "exclude_terms",
        "sources",
        "sites",
        "exclude_sites",
        "location",
        "limit",
        "offset",
        "sort",
        "resolve_urls",
    }
    unknown = set(value) - allowed
    if unknown:
        raise ValidationError(f"unknown batch search fields: {', '.join(sorted(unknown))}")
    query = value.get("query")
    if not isinstance(query, str):
        raise ValidationError("batch search query must be a string")
    arrays: dict[str, tuple[str, ...]] = {}
    for name in ("any_terms", "exclude_terms", "sources", "sites", "exclude_sites"):
        raw = value.get(name, [])
        if not isinstance(raw, list) or not all(isinstance(item, str) for item in raw):
            raise ValidationError(f"{name} must be an array of strings")
        arrays[name] = tuple(raw)
    return SearchRequest(
        query=query,
        when=_optional_string_field(value, "when"),
        after=_optional_string_field(value, "after"),
        before=_optional_string_field(value, "before"),
        exact_phrase=_optional_string_field(value, "exact_phrase"),
        any_terms=arrays["any_terms"],
        exclude_terms=arrays["exclude_terms"],
        sources=arrays["sources"],
        sites=arrays["sites"],
        exclude_sites=arrays["exclude_sites"],
        location=_optional_string_field(value, "location"),
        limit=_integer_field(value, "limit", 100),
        offset=_integer_field(value, "offset", 0),
        sort=_string_field(value, "sort", "feed"),
        resolve_urls=_boolean_field(value, "resolve_urls", False),
    )


def _optional_string_field(value: dict[str, object], name: str) -> str | None:
    raw = value.get(name)
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValidationError(f"{name} must be a string")
    return raw


def _string_field(value: dict[str, object], name: str, default: str) -> str:
    raw = value.get(name, default)
    if not isinstance(raw, str):
        raise ValidationError(f"{name} must be a string")
    return raw


def _integer_field(value: dict[str, object], name: str, default: int) -> int:
    raw = value.get(name, default)
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValidationError(f"{name} must be an integer")
    return raw


def _boolean_field(value: dict[str, object], name: str, default: bool) -> bool:
    raw = value.get(name, default)
    if not isinstance(raw, bool):
        raise ValidationError(f"{name} must be a boolean")
    return raw


def _parent_is_alive(parent_pid: int) -> bool:
    try:
        os.kill(parent_pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _shutdown_when_parent_exits(
    server: NewsAPIServer,
    parent_pid: int,
    *,
    check_interval: float = 0.5,
    is_alive: Callable[[int], bool] = _parent_is_alive,
) -> None:
    while True:
        time.sleep(check_interval)
        if not is_alive(parent_pid):
            server.shutdown()
            return
