"""Authenticated loopback job channel for the Scholar Chrome extension."""

from __future__ import annotations

from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import re
import secrets
import threading
import time
from typing import Any
from urllib.parse import urlsplit

from .errors import (
    AuthenticationRequiredError,
    HumanVerificationRequiredError,
    UpstreamError,
)


_EXTENSION_ORIGIN = re.compile(r"^chrome-extension://[a-p]{32}$")
_MAX_RESULT_BYTES = 1024 * 1024


@dataclass(frozen=True, slots=True)
class ChromeBridgeJob:
    id: str
    operation: str
    url: str

    def as_dict(self) -> dict[str, object]:
        return {
            "version": 1,
            "id": self.id,
            "operation": self.operation,
            "url": self.url,
        }


class ChromeBridge:
    """Own one authenticated browser job at a time."""

    def __init__(
        self,
        *,
        port: int,
        token: str,
        request_timeout_seconds: float,
        monotonic=time.monotonic,
    ) -> None:
        self.port = port
        self._token = token
        self._request_timeout_seconds = request_timeout_seconds
        self._monotonic = monotonic
        self._condition = threading.Condition()
        self._pending: ChromeBridgeJob | None = None
        self._claimed = False
        self._result: dict[str, Any] | None = None
        self._server = _ChromeBridgeHTTPServer(
            ("127.0.0.1", port),
            _ChromeBridgeHandler,
            bridge=self,
        )
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            name="scholar-chrome-bridge",
            daemon=True,
        )
        self._thread.start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=2)

    def request(self, operation: str, url: str) -> dict[str, Any]:
        job = ChromeBridgeJob(
            id=secrets.token_urlsafe(18),
            operation=operation,
            url=url,
        )
        deadline = self._monotonic() + self._request_timeout_seconds
        with self._condition:
            if self._pending is not None:
                raise UpstreamError("Google Scholar Chrome bridge is busy")
            self._pending = job
            self._claimed = False
            self._result = None
            self._condition.notify_all()
            while self._result is None:
                remaining = deadline - self._monotonic()
                if remaining <= 0:
                    self._clear_job()
                    raise UpstreamError(
                        "Google Scholar Chrome bridge did not respond; ensure the "
                        "Scholar Chrome extension is enabled"
                    )
                self._condition.wait(timeout=remaining)
            result = self._result
            self._clear_job()
        status = result.get("status")
        if status == "human_verification_required":
            raise HumanVerificationRequiredError(
                "Google Scholar requires human verification; complete it in the "
                "dedicated Chrome tab, then explicitly retry the Scholar tool"
            )
        if status == "authentication_required":
            raise AuthenticationRequiredError(
                "Google Scholar redirected the dedicated Chrome tab to sign-in"
            )
        if status != "completed":
            raise UpstreamError("Google Scholar Chrome bridge could not read the page")
        payload = result.get("payload")
        if not isinstance(payload, dict):
            raise UpstreamError("Google Scholar Chrome bridge returned malformed data")
        return payload

    def next_job(self, timeout_seconds: float) -> ChromeBridgeJob | None:
        deadline = self._monotonic() + timeout_seconds
        with self._condition:
            while self._pending is None or self._claimed:
                remaining = deadline - self._monotonic()
                if remaining <= 0:
                    return None
                self._condition.wait(timeout=remaining)
            self._claimed = True
            return self._pending

    def submit(self, job_id: str, result: dict[str, Any]) -> bool:
        with self._condition:
            if self._pending is None or self._pending.id != job_id:
                return False
            if self._result is not None:
                return True
            self._result = result
            self._condition.notify_all()
            return True

    def authorized(self, token: str) -> bool:
        return hmac.compare_digest(token, self._token)

    def _clear_job(self) -> None:
        self._pending = None
        self._claimed = False
        self._result = None
        self._condition.notify_all()


class _ChromeBridgeHTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, *args: object, bridge: ChromeBridge, **kwargs: object) -> None:
        self.bridge = bridge
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]


class _ChromeBridgeHandler(BaseHTTPRequestHandler):
    server: _ChromeBridgeHTTPServer
    protocol_version = "HTTP/1.1"

    def do_OPTIONS(self) -> None:
        if not self._valid_origin():
            self._empty(HTTPStatus.FORBIDDEN)
            return
        self.send_response(HTTPStatus.NO_CONTENT)
        self._cors_headers()
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header(
            "Access-Control-Allow-Headers",
            "Content-Type, X-Scholar-Bridge-Token",
        )
        self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        if not self._authorized():
            return
        path = urlsplit(self.path).path
        if path == "/v1/status":
            self._json(HTTPStatus.OK, {"ok": True, "version": 1})
            return
        if path != "/v1/jobs/next":
            self._empty(HTTPStatus.NOT_FOUND)
            return
        job = self.server.bridge.next_job(20.0)
        if job is None:
            self._empty(HTTPStatus.NO_CONTENT)
            return
        self._json(HTTPStatus.OK, job.as_dict())

    def do_POST(self) -> None:
        if not self._authorized():
            return
        match = re.fullmatch(r"/v1/jobs/([A-Za-z0-9_-]{16,64})/result", self.path)
        if match is None:
            self._empty(HTTPStatus.NOT_FOUND)
            return
        length = self._content_length()
        if length is None:
            return
        try:
            value = json.loads(self.rfile.read(length))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._empty(HTTPStatus.BAD_REQUEST)
            return
        if not isinstance(value, dict) or value.get("status") not in {
            "completed",
            "human_verification_required",
            "authentication_required",
            "error",
        }:
            self._empty(HTTPStatus.BAD_REQUEST)
            return
        accepted = self.server.bridge.submit(match.group(1), value)
        self._empty(HTTPStatus.NO_CONTENT if accepted else HTTPStatus.NOT_FOUND)

    def log_message(self, _format: str, *args: object) -> None:
        return

    def _authorized(self) -> bool:
        if not self._valid_origin():
            self._empty(HTTPStatus.FORBIDDEN)
            return False
        token = self.headers.get("X-Scholar-Bridge-Token", "")
        if not self.server.bridge.authorized(token):
            self._empty(HTTPStatus.UNAUTHORIZED)
            return False
        return True

    def _valid_origin(self) -> bool:
        return _EXTENSION_ORIGIN.fullmatch(self.headers.get("Origin", "")) is not None

    def _content_length(self) -> int | None:
        raw = self.headers.get("Content-Length")
        try:
            length = int(raw or "")
        except ValueError:
            self._empty(HTTPStatus.LENGTH_REQUIRED)
            return None
        if not 0 < length <= _MAX_RESULT_BYTES:
            self._empty(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            return None
        return length

    def _cors_headers(self) -> None:
        origin = self.headers.get("Origin", "")
        if _EXTENSION_ORIGIN.fullmatch(origin):
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Vary", "Origin")

    def _empty(self, status: HTTPStatus) -> None:
        self.send_response(status)
        self._cors_headers()
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _json(self, status: HTTPStatus, value: object) -> None:
        body = json.dumps(value, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self._cors_headers()
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
