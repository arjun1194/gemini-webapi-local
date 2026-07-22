"""Typed runtime configuration for the public Google News adapter."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
import re

from .errors import ConfigurationError
from .models import Edition


_LANGUAGE = re.compile(r"^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$")
_COUNTRY = re.compile(r"^[A-Za-z]{2}$")
_EDITION = re.compile(r"^[A-Za-z]{2}:[A-Za-z][A-Za-z0-9-]{1,15}$")


def _optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def _positive_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be an integer") from exc
    if value <= 0:
        raise ConfigurationError(f"{name} must be greater than zero")
    return value


def _non_negative_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be an integer") from exc
    if value < 0:
        raise ConfigurationError(f"{name} must not be negative")
    return value


def _positive_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be a number") from exc
    if value <= 0:
        raise ConfigurationError(f"{name} must be greater than zero")
    return value


@dataclass(frozen=True, slots=True)
class Settings:
    host: str = "127.0.0.1"
    port: int = 8797
    local_api_key: str | None = field(default=None, repr=False)
    language: str = "en-US"
    country: str = "US"
    edition: str | None = None
    timeout_seconds: float = 20.0
    cache_ttl_seconds: float = 300.0
    resolution_cache_ttl_seconds: float = 86_400.0
    requests_per_minute: int = 30
    retry_attempts: int = 2
    retry_backoff_seconds: float = 0.5
    max_response_bytes: int = 5 * 1024 * 1024
    max_batch_size: int = 20
    proxy_url: str | None = None

    @classmethod
    def from_env(cls) -> "Settings":
        settings = cls(
            host=os.environ.get("NEWS_WEB_HOST", "127.0.0.1").strip(),
            port=_positive_int("NEWS_WEB_PORT", 8797),
            local_api_key=_optional_text(os.environ.get("NEWS_WEB_LOCAL_API_KEY")),
            language=os.environ.get("NEWS_WEB_LANGUAGE", "en-US").strip(),
            country=os.environ.get("NEWS_WEB_COUNTRY", "US").strip(),
            edition=_optional_text(os.environ.get("NEWS_WEB_EDITION")),
            timeout_seconds=_positive_float("NEWS_WEB_TIMEOUT_SECONDS", 20.0),
            cache_ttl_seconds=_positive_float(
                "NEWS_WEB_CACHE_TTL_SECONDS", 300.0
            ),
            resolution_cache_ttl_seconds=_positive_float(
                "NEWS_WEB_RESOLUTION_CACHE_TTL_SECONDS", 86_400.0
            ),
            requests_per_minute=_positive_int(
                "NEWS_WEB_REQUESTS_PER_MINUTE", 30
            ),
            retry_attempts=_non_negative_int("NEWS_WEB_RETRY_ATTEMPTS", 2),
            retry_backoff_seconds=_positive_float(
                "NEWS_WEB_RETRY_BACKOFF_SECONDS", 0.5
            ),
            max_response_bytes=_positive_int(
                "NEWS_WEB_MAX_RESPONSE_BYTES", 5 * 1024 * 1024
            ),
            max_batch_size=_positive_int("NEWS_WEB_MAX_BATCH_SIZE", 20),
            proxy_url=_optional_text(os.environ.get("NEWS_WEB_PROXY")),
        )
        settings.validate()
        return settings

    @property
    def locale(self) -> Edition:
        country = self.country.upper()
        edition = self.edition or f"{country}:{self.language.split('-', 1)[0].lower()}"
        return Edition(self.language, country, edition)

    def validate(self) -> None:
        if self.host not in {"127.0.0.1", "localhost", "::1"}:
            raise ConfigurationError("Google News API must bind to localhost")
        if not 0 <= self.port <= 65535:
            raise ConfigurationError("NEWS_WEB_PORT must be between 0 and 65535")
        if not _LANGUAGE.fullmatch(self.language):
            raise ConfigurationError("NEWS_WEB_LANGUAGE must be a BCP-47 language tag")
        if not _COUNTRY.fullmatch(self.country):
            raise ConfigurationError("NEWS_WEB_COUNTRY must be a two-letter code")
        if self.edition is not None and not _EDITION.fullmatch(self.edition):
            raise ConfigurationError("NEWS_WEB_EDITION must look like US:en")
        if self.max_response_bytes < 1024:
            raise ConfigurationError("NEWS_WEB_MAX_RESPONSE_BYTES is too small")
        if self.max_batch_size > 100:
            raise ConfigurationError("NEWS_WEB_MAX_BATCH_SIZE must not exceed 100")
