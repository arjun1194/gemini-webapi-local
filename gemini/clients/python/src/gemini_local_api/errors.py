"""Repository-owned failures for the localhost API boundary."""

from __future__ import annotations


class GeminiApiError(Exception):
    """A typed HTTP failure returned by Gemini Web API Local."""

    def __init__(self, status_code: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


class GeminiTransportError(Exception):
    """The local API could not be reached or returned an invalid response."""


class GeminiDecodingError(GeminiTransportError):
    """The server response no longer matches this client's owned contract."""
