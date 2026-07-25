"""HTTP transport, session bootstrap, and secret-safe request construction."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from hashlib import sha1
import html
import http.client
from http.cookiejar import Cookie, CookieJar
import json
import re
import secrets
import socket
import threading
import time
import uuid
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.parse import urlsplit
from urllib.request import (
    build_opener,
    HTTPCookieProcessor,
    HTTPSHandler,
    ProxyHandler,
    Request,
)

from curl_cffi import CurlMime, CurlOpt
from curl_cffi.const import CurlIpResolve
from curl_cffi import requests as curl_requests
from curl_cffi.requests.exceptions import CurlError

from .config import CookieMaterial, Settings, load_cookie_material, parse_cookie_text
from .errors import AuthenticationError, UpstreamError
from .models import ConversationState, ModelMode
from .onboarding import save_cookie_text
from .protocol import (
    BatchRPC,
    STREAM_GENERATE_PATH,
    UpstreamAttachment,
    build_stream_generate_form,
)


ORIGIN = "https://gemini.google.com"
BATCH_EXECUTE_PATH = "/_/BardChatUi/data/batchexecute"
UPLOAD_ORIGIN = "https://content-push.googleapis.com"
UPLOAD_PATH = "/upload"
DEFAULT_UPLOAD_PUSH_ID = "feeds/mcudyrk2a4khkz"
_BUILD_PATTERN = re.compile(r"boq_assistant-bard-web-server_[A-Za-z0-9._-]+")
_TOKEN_PATTERNS = (
    re.compile(r'"SNlM0e"\s*:\s*"((?:\\.|[^"\\])*)"'),
    re.compile(r'SNlM0e\\?"\s*:\s*\\?"((?:\\.|[^"\\])*)'),
)
_PUSH_ID_PATTERN = re.compile(r'"qKIAYe"\s*:\s*"((?:\\.|[^"\\])*)"')
_UPLOAD_REFERENCE_PATTERN = re.compile(r"^/[A-Za-z0-9._/-]{1,1024}$")


def _create_ipv4_connection(
    address: tuple[str, int],
    timeout: float | object = socket._GLOBAL_DEFAULT_TIMEOUT,
    source_address: tuple[str, int] | None = None,
) -> socket.socket:
    """Connect through IPv4 when a host advertises unusable IPv6 routes."""

    host, port = address
    last_error: OSError | None = None
    for family, socktype, protocol, _canonical_name, socket_address in socket.getaddrinfo(
        host,
        port,
        socket.AF_INET,
        socket.SOCK_STREAM,
    ):
        connection = None
        try:
            connection = socket.socket(family, socktype, protocol)
            if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                connection.settimeout(timeout)  # type: ignore[arg-type]
            if source_address:
                connection.bind(source_address)
            connection.connect(socket_address)
            return connection
        except OSError as exc:
            last_error = exc
            if connection is not None:
                connection.close()
    if last_error is not None:
        raise last_error
    raise OSError("No IPv4 address was available for the upstream host")


class _IPv4HTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *args: object, **kwargs: object) -> None:
        super().__init__(*args, **kwargs)
        self._create_connection = _create_ipv4_connection


class _IPv4HTTPSHandler(HTTPSHandler):
    def https_open(self, request: Request):
        return self.do_open(
            _IPv4HTTPSConnection,
            request,
            context=self._context,
        )


@dataclass(frozen=True, slots=True)
class BootstrapMetadata:
    xsrf_token: str
    build_label: str
    push_id: str | None
    fetched_at: float

    def __repr__(self) -> str:
        return (
            "BootstrapMetadata(xsrf_token='<redacted>', "
            f"build_label={self.build_label!r}, push_id='<redacted>', "
            f"fetched_at={self.fetched_at!r})"
        )


@dataclass(frozen=True, slots=True)
class BootstrapPage:
    document: str
    final_url: str
    status: int
    content_type: str


def extract_bootstrap_metadata(
    document: str,
    *,
    xsrf_override: str | None = None,
    build_override: str | None = None,
) -> BootstrapMetadata:
    decoded = html.unescape(document)
    token = xsrf_override
    if not token:
        for pattern in _TOKEN_PATTERNS:
            match = pattern.search(decoded)
            if match:
                token = _decode_json_fragment(match.group(1))
                break
    build = build_override
    if not build:
        match = _BUILD_PATTERN.search(decoded)
        build = match.group(0) if match else None
    if not token:
        raise AuthenticationError(
            "Could not find Gemini's XSRF token. Refresh the cookie or set "
            "GEMINI_WEB_XSRF_TOKEN as a temporary override."
        )
    if not build:
        raise AuthenticationError(
            "Could not find Gemini's current build label. Set "
            "GEMINI_WEB_BUILD_LABEL as a temporary override."
        )
    push_match = _PUSH_ID_PATTERN.search(decoded)
    push_id = _decode_json_fragment(push_match.group(1)) if push_match else None
    return BootstrapMetadata(token, build, push_id, time.monotonic())


class GeminiWebTransport:
    """A stateful transport for the generated StreamGenerate web RPC."""

    def __init__(self, settings: Settings) -> None:
        settings.validate()
        self.settings = settings
        self._cookies = load_cookie_material(settings)
        self._cookie_jar = _build_cookie_jar(self._cookies)
        self._last_cookie_header = self._cookies.header
        self._cookie_lock = threading.Lock()
        self._metadata: BootstrapMetadata | None = None
        self._metadata_lock = threading.Lock()
        self._opener = self._build_opener()
        self._upload_session = curl_requests.Session(
            impersonate="chrome",
            proxy=settings.proxy_url,
            allow_redirects=True,
            curl_options=(
                {CurlOpt.IPRESOLVE: CurlIpResolve.V4}
                if settings.ip_family == "ipv4"
                else None
            ),
        )

    @property
    def account_prefix(self) -> str:
        return f"/u/{self.settings.auth_user}" if self.settings.auth_user else ""

    def bootstrap(self, *, force: bool = False) -> BootstrapMetadata:
        with self._metadata_lock:
            if (
                not force
                and self._metadata is not None
                and time.monotonic() - self._metadata.fetched_at
                < self.settings.bootstrap_ttl_seconds
            ):
                return self._metadata
            page = self._fetch_bootstrap_page()
            self._metadata = extract_bootstrap_metadata(
                page.document,
                xsrf_override=self.settings.xsrf_token,
                build_override=self.settings.build_label,
            )
            return self._metadata

    def bootstrap_diagnostics(self) -> dict[str, object]:
        """Return non-secret facts about the page used for session bootstrap."""

        page = self._fetch_bootstrap_page()
        final_url = urlsplit(page.final_url)
        document = page.document
        return {
            "status": page.status,
            "final_host": final_url.hostname,
            "final_path": final_url.path,
            "content_type": page.content_type,
            "document_bytes": len(document.encode("utf-8")),
            "xsrf_key_literal": '"SNlM0e"' in document,
            "xsrf_key_escaped": 'SNlM0e\\"' in document,
            "build_label_found": _BUILD_PATTERN.search(document) is not None,
            "looks_like_google_sign_in": (
                final_url.hostname == "accounts.google.com"
                or "accounts.google.com/ServiceLogin" in document
            ),
        }

    def replace_cookies(self, cookie_header: str) -> int:
        """Atomically replace the browser session and invalidate bootstrap metadata."""

        material = parse_cookie_text(cookie_header)
        with self._metadata_lock:
            with self._cookie_lock:
                if material.header == self._last_cookie_header:
                    return len(material.pairs)
                if self.settings.cookie_file is not None:
                    save_cookie_text(
                        material.header,
                        self.settings.cookie_file,
                        replace=True,
                    )
                self._cookie_jar.clear()
                for cookie in _build_cookie_jar(material):
                    self._cookie_jar.set_cookie(cookie)
                self._cookies = material
                self._last_cookie_header = material.header
                self._metadata = None
        return len(material.pairs)

    def stream_generate(
        self,
        prompt: str,
        *,
        mode: ModelMode,
        thinking_level: int,
        state: ConversationState | None = None,
        attachments: tuple[UpstreamAttachment, ...] = (),
        deep_research: bool = False,
        model_id: str | None = None,
        model_capacity: int = 2,
    ) -> Iterator[bytes]:
        metadata = self.bootstrap()
        query = urlencode(
            {
                "bl": metadata.build_label,
                "hl": self.settings.language,
                "_reqid": str(secrets.randbelow(900_000) + 100_000),
                "rt": "c",
            }
        )
        url = f"{ORIGIN}{self.account_prefix}{STREAM_GENERATE_PATH}?{query}"
        request_uuid = str(uuid.uuid4()).upper()
        form = build_stream_generate_form(
            prompt,
            mode=mode,
            thinking_level=thinking_level,
            language=self.settings.language,
            state=state,
            xsrf_token=metadata.xsrf_token,
            attachments=attachments,
            deep_research=deep_research,
            request_uuid=request_uuid,
        )
        headers = self._headers(content_type=True)
        if model_id:
            headers.update(
                _model_request_headers(
                    model_id, capacity=model_capacity, request_uuid=request_uuid
                )
            )
        request = Request(
            url,
            data=urlencode(form).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            response = self._opener.open(request, timeout=self.settings.timeout_seconds)
        except HTTPError as exc:
            status = exc.code
            exc.close()
            if status in {400, 401, 403}:
                self._metadata = None
            raise UpstreamError(
                f"Gemini Web rejected StreamGenerate with HTTP {status}", status=status
            ) from exc
        except (URLError, TimeoutError, OSError) as exc:
            # Never replay generation automatically: a failed read may still have
            # created a response upstream.
            raise UpstreamError("Gemini Web generation request failed") from exc
        self._persist_rotated_cookies()

        def lines() -> Iterator[bytes]:
            try:
                yield from response
            except (TimeoutError, OSError) as exc:
                raise UpstreamError("Gemini Web stream ended unexpectedly") from exc
            finally:
                response.close()

        return lines()

    def batch_execute(
        self,
        payloads: tuple[BatchRPC, ...],
        *,
        source_path: str = "/app",
    ) -> tuple[bytes, ...]:
        """Execute named read/status RPCs through Gemini Web's batchexecute."""

        if not payloads:
            raise ValueError("payloads must not be empty")
        metadata = self.bootstrap()
        query = urlencode(
            {
                "rpcids": ",".join(payload.rpc_id for payload in payloads),
                "bl": metadata.build_label,
                "hl": self.settings.language,
                "_reqid": str(secrets.randbelow(900_000) + 100_000),
                "rt": "c",
                "source-path": source_path,
            }
        )
        url = f"{ORIGIN}{self.account_prefix}{BATCH_EXECUTE_PATH}?{query}"
        body = {
            "at": metadata.xsrf_token,
            "f.req": json.dumps(
                [[payload.serialize() for payload in payloads]],
                separators=(",", ":"),
                ensure_ascii=False,
            ),
        }
        headers = self._headers(content_type=True)
        headers.update(
            {
                "x-goog-ext-525001261-jspb": "[1,null,null,null,null,null,null,null,[4]]",
                "x-goog-ext-73010989-jspb": "[0]",
            }
        )
        request = Request(
            url,
            data=urlencode(body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            response = self._opener.open(request, timeout=self.settings.timeout_seconds)
        except HTTPError as exc:
            status = exc.code
            exc.close()
            if status in {400, 401, 403}:
                self._metadata = None
            raise UpstreamError(
                f"Gemini Web rejected batchexecute with HTTP {status}", status=status
            ) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise UpstreamError("Gemini Web batchexecute request failed") from exc

        lines: list[bytes] = []
        total = 0
        try:
            for line in response:
                total += len(line)
                if total > 16 * 1024 * 1024:
                    raise UpstreamError("Gemini Web batchexecute response was too large")
                lines.append(line)
        except (TimeoutError, OSError) as exc:
            raise UpstreamError("Gemini Web batchexecute response ended unexpectedly") from exc
        finally:
            response.close()
        self._persist_rotated_cookies()
        return tuple(lines)

    def upload_file(self, data: bytes, *, filename: str, mime_type: str) -> str:
        """Upload original bytes and return a validated opaque Gemini reference."""

        metadata = self.bootstrap()
        push_id = metadata.push_id or DEFAULT_UPLOAD_PUSH_ID
        if not data:
            raise ValueError("file data must not be empty")
        if any(character in filename for character in {'\r', '\n', '"'}):
            raise ValueError("filename contains unsupported characters")

        response = None
        multipart = CurlMime()
        multipart.addpart(
            name="file",
            content_type=mime_type,
            filename=filename,
            data=data,
        )
        try:
            response = self._upload_session.post(
                f"{UPLOAD_ORIGIN}{UPLOAD_PATH}",
                headers={
                    "Origin": ORIGIN,
                    "Referer": f"{ORIGIN}/",
                    "X-Tenant-Id": "bard-storage",
                    "Push-ID": push_id,
                },
                multipart=multipart,
                timeout=self.settings.timeout_seconds,
            )
            status = response.status_code
            if status < 200 or status >= 300:
                raise UpstreamError(
                    f"Gemini Web rejected file upload with HTTP {status}",
                    status=status,
                )
            encoded_reference = response.content
            if len(encoded_reference) > 4096:
                raise UpstreamError(
                    "Gemini Web returned an invalid upload reference"
                )
            reference = encoded_reference.decode("utf-8", errors="strict").strip()
        except UpstreamError:
            raise
        except UnicodeDecodeError as exc:
            raise UpstreamError(
                "Gemini Web returned an invalid upload reference"
            ) from exc
        except (CurlError, TimeoutError, OSError) as exc:
            raise UpstreamError("Gemini Web file upload failed") from exc
        finally:
            multipart.close()
            if response is not None:
                response.close()
        if not _UPLOAD_REFERENCE_PATTERN.fullmatch(reference):
            raise UpstreamError("Gemini Web returned an invalid upload reference")
        return reference

    def _headers(self, *, content_type: bool) -> dict[str, str]:
        headers = {
            "Accept": "*/*",
            "Origin": ORIGIN,
            "Referer": f"{ORIGIN}{self.account_prefix}/app",
            "User-Agent": (
                "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
            ),
            "X-Same-Domain": "1",
        }
        if content_type:
            headers["Content-Type"] = "application/x-www-form-urlencoded;charset=UTF-8"
        if self.settings.auth_user is not None:
            headers["X-Goog-AuthUser"] = self.settings.auth_user
        sapisid = self._current_sapisid()
        if sapisid:
            headers["Authorization"] = _sapisid_hash(sapisid, ORIGIN)
        return headers

    def _fetch_bootstrap_page(self) -> BootstrapPage:
        url = f"{ORIGIN}{self.account_prefix}/app"
        request = Request(url, headers=self._headers(content_type=False), method="GET")
        try:
            with self._opener.open(request, timeout=self.settings.timeout_seconds) as response:
                document = response.read().decode("utf-8", errors="replace")
                self._persist_rotated_cookies()
                return BootstrapPage(
                    document=document,
                    final_url=response.geturl(),
                    status=response.status,
                    content_type=response.headers.get_content_type(),
                )
        except HTTPError as exc:
            status = exc.code
            exc.close()
            raise AuthenticationError(
                f"Gemini session bootstrap failed with HTTP {status}"
            ) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise AuthenticationError("Could not reach Gemini for session bootstrap") from exc

    def _build_opener(self):
        https_handler = (
            _IPv4HTTPSHandler()
            if self.settings.ip_family == "ipv4"
            else HTTPSHandler()
        )
        handlers: list[object] = [HTTPCookieProcessor(self._cookie_jar), https_handler]
        if self.settings.proxy_url:
            handlers.insert(
                0,
                ProxyHandler(
                    {"http": self.settings.proxy_url, "https": self.settings.proxy_url}
                ),
            )
        return build_opener(*handlers)

    def _current_sapisid(self) -> str | None:
        for cookie in self._cookie_jar:
            if cookie.name in {"SAPISID", "__Secure-3PAPISID"} and not cookie.is_expired():
                return cookie.value
        return None

    def _persist_rotated_cookies(self) -> None:
        if self.settings.cookie_file is None:
            return
        with self._cookie_lock:
            pairs = [
                (cookie.name, cookie.value)
                for cookie in self._cookie_jar
                if not cookie.is_expired()
            ]
            if not pairs:
                return
            header = "; ".join(f"{name}={value}" for name, value in pairs)
            if header == self._last_cookie_header:
                return
            save_cookie_text(header, self.settings.cookie_file, replace=True)
            self._last_cookie_header = header


def _model_request_headers(
    model_id: str, *, capacity: int, request_uuid: str
) -> dict[str, str]:
    if not re.fullmatch(r"[0-9a-f]{16}", model_id):
        raise ValueError("model_id must be a 16-character lowercase hex identifier")
    if capacity <= 0:
        raise ValueError("model capacity must be positive")
    return {
        "x-goog-ext-525001261-jspb": (
            f'[1,null,null,null,"{model_id}",null,null,0,[4],null,null,{capacity}]'
        ),
        "x-goog-ext-73010989-jspb": "[0]",
        "x-goog-ext-73010990-jspb": "[0]",
        "x-goog-ext-525005358-jspb": json.dumps(
            [request_uuid, 1], separators=(",", ":")
        ),
    }


def _sapisid_hash(sapisid: str, origin: str) -> str:
    timestamp = int(time.time())
    digest = sha1(
        f"{timestamp} {sapisid} {origin}".encode("utf-8"), usedforsecurity=False
    ).hexdigest()
    return f"SAPISIDHASH {timestamp}_{digest}"


def _build_cookie_jar(material: CookieMaterial) -> CookieJar:
    jar = CookieJar()
    for name, value in material.pairs:
        jar.set_cookie(
            Cookie(
                version=0,
                name=name,
                value=value,
                port=None,
                port_specified=False,
                domain=".google.com",
                domain_specified=True,
                domain_initial_dot=True,
                path="/",
                path_specified=True,
                secure=True,
                expires=None,
                discard=True,
                comment=None,
                comment_url=None,
                rest={"HttpOnly": None},
                rfc2109=False,
            )
        )
    return jar


def _decode_json_fragment(value: str) -> str:
    try:
        return json.loads(f'"{value}"')
    except json.JSONDecodeError:
        return value.replace("\\u003d", "=").replace("\\/", "/")
