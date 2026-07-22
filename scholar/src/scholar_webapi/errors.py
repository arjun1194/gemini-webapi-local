"""System-owned failures for the Google Scholar adapter."""

from __future__ import annotations


class ScholarWebError(Exception):
    """Base error for the adapter."""


class ConfigurationError(ScholarWebError):
    """Runtime configuration is missing or unsafe."""


class ValidationError(ScholarWebError):
    """Caller input cannot be represented safely by Scholar."""


class UpstreamError(ScholarWebError):
    """Google Scholar returned an HTTP or network failure."""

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
    """Scholar asked this client to reduce its request rate."""


class AuthenticationRequiredError(UpstreamError):
    """A public-looking Scholar surface redirected to Google sign-in."""


class HumanVerificationRequiredError(UpstreamError):
    """Scholar presented a CAPTCHA or unusual-traffic challenge."""


class ProtocolError(ScholarWebError):
    """The Scholar response no longer matches the isolated HTML codec."""
