"""System-owned failures for the Google News adapter."""

from __future__ import annotations


class NewsWebError(Exception):
    """Base error for the adapter."""


class ConfigurationError(NewsWebError):
    """Runtime configuration is missing or unsafe."""


class ValidationError(NewsWebError):
    """Caller input cannot be represented safely by the upstream feed."""


class UpstreamError(NewsWebError):
    """Google News returned an HTTP or network failure."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        retry_after_seconds: float | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.retry_after_seconds = retry_after_seconds


class RateLimitError(UpstreamError):
    """Google News asked the client to reduce its request rate."""


class ProtocolError(NewsWebError):
    """The Google News response no longer matches the isolated codec."""


class ArticleResolutionError(NewsWebError):
    """A Google News wrapper URL could not be resolved to a publisher URL."""
