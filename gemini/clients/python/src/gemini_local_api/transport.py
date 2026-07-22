"""HTTP transport implementation isolated from the public client types."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Protocol
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .errors import GeminiTransportError


@dataclass(frozen=True, slots=True)
class HttpRequest:
    method: str
    url: str
    headers: Mapping[str, str]
    body: bytes | None = None


@dataclass(frozen=True, slots=True)
class HttpResponse:
    status_code: int
    body: bytes


@dataclass(frozen=True, slots=True)
class StreamResponse:
    status_code: int
    events: Iterator[str]
    error_body: bytes = b""


class HttpTransport(Protocol):
    def send(self, request: HttpRequest) -> HttpResponse: ...

    def stream(self, request: HttpRequest) -> StreamResponse: ...


class UrlLibHttpTransport:
    """Standard-library transport with no implicit retry behavior."""

    def __init__(self, *, timeout_seconds: float = 200.0) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self._timeout_seconds = timeout_seconds

    def send(self, request: HttpRequest) -> HttpResponse:
        raw = self._request(request)
        try:
            return HttpResponse(raw.status, raw.read())
        finally:
            raw.close()

    def stream(self, request: HttpRequest) -> StreamResponse:
        raw = self._request(request)
        if not 200 <= raw.status < 300:
            try:
                return StreamResponse(raw.status, iter(()), raw.read())
            finally:
                raw.close()

        def events() -> Iterator[str]:
            data_lines: list[str] = []
            try:
                for line_bytes in raw:
                    line = line_bytes.decode("utf-8").rstrip("\r\n")
                    if line == "":
                        if data_lines:
                            yield "\n".join(data_lines)
                            data_lines.clear()
                        continue
                    if line.startswith("data:"):
                        data_lines.append(line[5:].lstrip(" "))
                if data_lines:
                    yield "\n".join(data_lines)
            finally:
                raw.close()

        return StreamResponse(raw.status, events())

    def _request(self, request: HttpRequest):
        raw_request = Request(
            request.url,
            data=request.body,
            headers=dict(request.headers),
            method=request.method,
        )
        try:
            return urlopen(raw_request, timeout=self._timeout_seconds)
        except HTTPError as error:
            return error
        except (OSError, URLError) as error:
            raise GeminiTransportError(f"Local Gemini API request failed: {error}") from error
