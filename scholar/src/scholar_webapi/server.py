"""Localhost HTTP delivery boundary for Google Scholar use cases."""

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

from .client import ScholarClient
from .config import Settings
from .errors import (
    AuthenticationRequiredError,
    HumanVerificationRequiredError,
    ProtocolError,
    RateLimitError,
    ScholarWebError,
    UpstreamError,
    ValidationError,
)
from .models import SearchRequest
from .openapi import openapi_document
from .serialization import (
    author_profile_dict,
    author_search_page_dict,
    citation_bundle_dict,
    citation_export_dict,
    paper_dict,
    profile_article_dict,
    search_page_dict,
)


_PAPER = re.compile(r"^/v1/papers/(?P<paper_id>[A-Za-z0-9_-]+)$")
_CITED_BY = re.compile(r"^/v1/papers/(?P<cluster_id>[0-9]+)/citations$")
_RELATED = re.compile(r"^/v1/papers/(?P<paper_id>[A-Za-z0-9_-]+)/related$")
_VERSIONS = re.compile(r"^/v1/papers/(?P<cluster_id>[0-9]+)/versions$")
_CITATION = re.compile(
    r"^/v1/papers/(?P<paper_id>[A-Za-z0-9_-]+)/citation$"
)
_CITATION_EXPORT = re.compile(
    r"^/v1/papers/(?P<paper_id>[A-Za-z0-9_-]+)/citation/export$"
)
_AUTHOR = re.compile(r"^/v1/authors/(?P<author_id>[A-Za-z0-9_-]+)$")
_PROFILE_ARTICLE = re.compile(
    r"^/v1/authors/(?P<author_id>[A-Za-z0-9_-]+)/articles/"
    r"(?P<article_id>[A-Za-z0-9_:-]+)$"
)
_MAX_JSON_BYTES = 1024 * 1024


class ScholarAPIHandler(BaseHTTPRequestHandler):
    server_version = "GoogleScholarWebLocal/0.1"
    protocol_version = "HTTP/1.1"

    @property
    def api_server(self) -> "ScholarAPIServer":
        return self.server  # type: ignore[return-value]

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        path = parsed.path
        if path == "/health":
            self._json(
                HTTPStatus.OK,
                {
                    "status": "ok",
                    "service": "google-scholar-webapi-local",
                    "upstream": "not_probed",
                    "unofficial": True,
                    "account_session_used": False,
                    "bulk_access_supported": False,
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
            if path == "/v1/search":
                page = self.api_server.client.search(
                    _required(query, "q"),
                    exact_phrase=_optional(query, "exact_phrase"),
                    any_words=_many(query, "any"),
                    exclude_words=_many(query, "exclude"),
                    authors=_many(query, "author"),
                    publication=_optional(query, "publication"),
                    year_from=_optional_integer(query, "year_from"),
                    year_to=_optional_integer(query, "year_to"),
                    scope=_optional(query, "scope") or "anywhere",
                    sort=_optional(query, "sort") or "relevance",
                    include_patents=_boolean(
                        query, "include_patents", default=True
                    ),
                    include_citations=_boolean(
                        query, "include_citations", default=True
                    ),
                    **_page_options(query),
                )
                self._json(HTTPStatus.OK, search_page_dict(page))
                return
            if path == "/v1/authors:search":
                page = self.api_server.client.search_authors(
                    _required(query, "q"),
                    next_token=_optional(query, "next_token"),
                )
                self._json(HTTPStatus.OK, author_search_page_dict(page))
                return
            if match := _PAPER.fullmatch(path):
                paper = self.api_server.client.paper(match.group("paper_id"))
                self._json(HTTPStatus.OK, paper_dict(paper))
                return
            if match := _CITED_BY.fullmatch(path):
                page = self.api_server.client.cited_by(
                    match.group("cluster_id"),
                    **_page_options(query),
                )
                self._json(HTTPStatus.OK, search_page_dict(page))
                return
            if match := _RELATED.fullmatch(path):
                page = self.api_server.client.related(
                    match.group("paper_id"),
                    **_page_options(query),
                )
                self._json(HTTPStatus.OK, search_page_dict(page))
                return
            if match := _VERSIONS.fullmatch(path):
                page = self.api_server.client.versions(
                    match.group("cluster_id"),
                    **_page_options(query),
                )
                self._json(HTTPStatus.OK, search_page_dict(page))
                return
            if match := _CITATION_EXPORT.fullmatch(path):
                value = self.api_server.client.export_citation(
                    match.group("paper_id"),
                    _required(query, "format"),
                    position=_integer(query, "position", default=0),
                )
                self._json(HTTPStatus.OK, citation_export_dict(value))
                return
            if match := _CITATION.fullmatch(path):
                value = self.api_server.client.citation(
                    match.group("paper_id"),
                    position=_integer(query, "position", default=0),
                )
                self._json(HTTPStatus.OK, citation_bundle_dict(value))
                return
            if match := _PROFILE_ARTICLE.fullmatch(path):
                article = self.api_server.client.profile_article(
                    match.group("author_id"),
                    unquote(match.group("article_id")),
                )
                self._json(HTTPStatus.OK, profile_article_dict(article))
                return
            if match := _AUTHOR.fullmatch(path):
                profile = self.api_server.client.author_profile(
                    match.group("author_id"),
                    start=_integer(query, "start", default=0),
                    page_size=_integer(query, "page_size", default=20),
                    sort=_optional(query, "sort") or "citations",
                )
                self._json(HTTPStatus.OK, author_profile_dict(profile))
                return
            self._error(
                HTTPStatus.NOT_FOUND,
                "route_not_found",
                "Route not found",
            )
        except Exception as exc:
            self._handle_error(exc)

    def do_POST(self) -> None:
        path = urlsplit(self.path).path
        if not self._authorized():
            return
        try:
            body = self._read_json_body()
            if path == "/v1/search:batch":
                if (
                    not isinstance(body, dict)
                    or not isinstance(body.get("requests"), list)
                ):
                    raise ValidationError("body.requests must be an array")
                requests = tuple(
                    _search_request(value) for value in body["requests"]
                )
                pages = self.api_server.client.batch_search(requests)
                self._json(
                    HTTPStatus.OK,
                    {
                        "object": "list",
                        "data": [search_page_dict(page) for page in pages],
                    },
                )
                return
            self._error(
                HTTPStatus.NOT_FOUND,
                "route_not_found",
                "Route not found",
            )
        except Exception as exc:
            self._handle_error(exc)

    def _capabilities(self) -> dict[str, object]:
        return {
            "object": "scholar.capabilities",
            "public_paper_search": True,
            "advanced_search_filters": True,
            "date_and_relevance_sorting": True,
            "cited_by_relationships": True,
            "related_papers": True,
            "paper_versions": True,
            "public_author_profiles": True,
            "profile_publications_and_metrics": True,
            "formatted_citations": [
                "MLA",
                "APA",
                "Chicago",
                "Harvard",
                "Vancouver",
            ],
            "citation_exports": [
                "bibtex",
                "endnote",
                "refman",
                "refworks",
            ],
            "bounded_batch_search": True,
            "cache": True,
            "author_search_may_require_sign_in": True,
            "my_library": False,
            "alerts": False,
            "profile_mutations": False,
            "pdf_or_publisher_content_fetching": False,
            "captcha_bypass": False,
            "bulk_access": False,
        }

    def _authorized(self) -> bool:
        expected = self.api_server.settings.local_api_key
        if not expected:
            return True
        authorization = self.headers.get("Authorization", "")
        bearer = (
            authorization.removeprefix("Bearer ")
            if authorization.startswith("Bearer ")
            else ""
        )
        supplied = bearer or self.headers.get("x-api-key", "")
        if supplied and hmac.compare_digest(supplied, expected):
            return True
        self._error(
            HTTPStatus.UNAUTHORIZED,
            "invalid_api_key",
            "Invalid local API key",
        )
        return False

    def _read_json_body(self) -> object:
        if self.headers.get_content_type() != "application/json":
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
            self._error(
                HTTPStatus.BAD_REQUEST,
                "invalid_request_error",
                str(exc),
            )
        elif isinstance(exc, HumanVerificationRequiredError):
            self._error(
                HTTPStatus.SERVICE_UNAVAILABLE,
                "human_verification_required",
                str(exc),
            )
        elif isinstance(exc, AuthenticationRequiredError):
            self._error(
                HTTPStatus.UNAUTHORIZED,
                "upstream_authentication_required",
                str(exc),
            )
        elif isinstance(exc, RateLimitError):
            headers = None
            if exc.retry_after_seconds is not None:
                headers = {
                    "Retry-After": str(
                        max(0, int(exc.retry_after_seconds))
                    )
                }
            self._error(
                HTTPStatus.TOO_MANY_REQUESTS,
                "upstream_rate_limit",
                str(exc),
                headers=headers,
            )
        elif isinstance(exc, ProtocolError):
            self._error(
                HTTPStatus.BAD_GATEWAY,
                "upstream_protocol_changed",
                str(exc),
            )
        elif isinstance(exc, UpstreamError):
            status = (
                HTTPStatus.NOT_FOUND
                if exc.status == 404
                else HTTPStatus.BAD_GATEWAY
            )
            self._error(status, "upstream_error", str(exc))
        elif isinstance(exc, ScholarWebError):
            self._error(
                HTTPStatus.BAD_GATEWAY,
                "scholar_web_error",
                str(exc),
            )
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
        self.send_header(
            "Content-Type",
            "application/json; charset=utf-8",
        )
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


class ScholarAPIServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        settings: Settings,
        client: ScholarClient | None = None,
    ) -> None:
        settings.validate()
        self.settings = settings
        self.client = client or ScholarClient(settings)
        if settings.host == "::1":
            self.address_family = socket.AF_INET6
        super().__init__((settings.host, settings.port), ScholarAPIHandler)


def serve(
    settings: Settings | None = None,
    *,
    parent_pid: int | None = None,
) -> None:
    settings = settings or Settings.from_env()
    server = ScholarAPIServer(settings)
    print(
        f"Unofficial Google Scholar API listening on "
        f"http://{settings.host}:{settings.port} "
        "(personal, low-volume, local use only)"
    )
    if parent_pid is not None:
        threading.Thread(
            target=_shutdown_when_parent_exits,
            args=(server, parent_pid),
            name="scholar-parent-monitor",
            daemon=True,
        ).start()
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def _page_options(query: dict[str, list[str]]) -> dict[str, int]:
    return {
        "start": _integer(query, "start", default=0),
        "page_size": _integer(query, "page_size", default=10),
    }


def _required(query: dict[str, list[str]], name: str) -> str:
    value = _optional(query, name)
    if value is None:
        raise ValidationError(f"{name} is required")
    return value


def _optional(
    query: dict[str, list[str]],
    name: str,
) -> str | None:
    values = query.get(name)
    if not values:
        return None
    if len(values) != 1:
        raise ValidationError(f"{name} must be provided once")
    value = values[0].strip()
    return value or None


def _many(
    query: dict[str, list[str]],
    name: str,
) -> tuple[str, ...]:
    return tuple(
        value.strip()
        for value in query.get(name, [])
        if value.strip()
    )


def _integer(
    query: dict[str, list[str]],
    name: str,
    *,
    default: int,
) -> int:
    raw = _optional(query, name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValidationError(f"{name} must be an integer") from exc


def _optional_integer(
    query: dict[str, list[str]],
    name: str,
) -> int | None:
    raw = _optional(query, name)
    if raw is None:
        return None
    try:
        return int(raw)
    except ValueError as exc:
        raise ValidationError(f"{name} must be an integer") from exc


def _boolean(
    query: dict[str, list[str]],
    name: str,
    *,
    default: bool,
) -> bool:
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
        raise ValidationError(
            "each batch search request must be an object"
        )
    allowed = {
        "query",
        "exact_phrase",
        "any_words",
        "exclude_words",
        "authors",
        "publication",
        "year_from",
        "year_to",
        "scope",
        "sort",
        "include_patents",
        "include_citations",
        "start",
        "page_size",
    }
    unknown = set(value) - allowed
    if unknown:
        raise ValidationError(
            f"unknown batch search fields: {', '.join(sorted(unknown))}"
        )
    query = value.get("query")
    if not isinstance(query, str):
        raise ValidationError("batch search query must be a string")
    arrays: dict[str, tuple[str, ...]] = {}
    for name in ("any_words", "exclude_words", "authors"):
        raw = value.get(name, [])
        if (
            not isinstance(raw, list)
            or not all(isinstance(item, str) for item in raw)
        ):
            raise ValidationError(f"{name} must be an array of strings")
        arrays[name] = tuple(raw)
    return SearchRequest(
        query=query,
        exact_phrase=_optional_string_field(value, "exact_phrase"),
        any_words=arrays["any_words"],
        exclude_words=arrays["exclude_words"],
        authors=arrays["authors"],
        publication=_optional_string_field(value, "publication"),
        year_from=_optional_integer_field(value, "year_from"),
        year_to=_optional_integer_field(value, "year_to"),
        scope=_string_field(value, "scope", "anywhere"),
        sort=_string_field(value, "sort", "relevance"),
        include_patents=_boolean_field(
            value,
            "include_patents",
            True,
        ),
        include_citations=_boolean_field(
            value,
            "include_citations",
            True,
        ),
        start=_integer_field(value, "start", 0),
        page_size=_integer_field(value, "page_size", 10),
    )


def _optional_string_field(
    value: dict[str, object],
    name: str,
) -> str | None:
    raw = value.get(name)
    if raw is None:
        return None
    if not isinstance(raw, str):
        raise ValidationError(f"{name} must be a string")
    return raw


def _string_field(
    value: dict[str, object],
    name: str,
    default: str,
) -> str:
    raw = value.get(name, default)
    if not isinstance(raw, str):
        raise ValidationError(f"{name} must be a string")
    return raw


def _integer_field(
    value: dict[str, object],
    name: str,
    default: int,
) -> int:
    raw = value.get(name, default)
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValidationError(f"{name} must be an integer")
    return raw


def _optional_integer_field(
    value: dict[str, object],
    name: str,
) -> int | None:
    raw = value.get(name)
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise ValidationError(f"{name} must be an integer")
    return raw


def _boolean_field(
    value: dict[str, object],
    name: str,
    default: bool,
) -> bool:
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
    server: ScholarAPIServer,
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
