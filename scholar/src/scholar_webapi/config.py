"""Typed runtime configuration for the public Google Scholar adapter."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
import re

from .errors import ConfigurationError


_LANGUAGE = re.compile(r"^[A-Za-z]{2,8}(?:-[A-Za-z0-9]{1,8})*$")


def _optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.strip()
    return normalized or None


def _integer(name: str, default: int, *, minimum: int = 0) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be an integer") from exc
    if value < minimum:
        raise ConfigurationError(f"{name} must be at least {minimum}")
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
    port: int = 8807
    local_api_key: str | None = field(default=None, repr=False)
    language: str = "en"
    timeout_seconds: float = 20.0
    cache_ttl_seconds: float = 900.0
    export_cache_ttl_seconds: float = 86_400.0
    requests_per_minute: int = 6
    retry_attempts: int = 1
    retry_backoff_seconds: float = 1.0
    max_response_bytes: int = 5 * 1024 * 1024
    max_batch_size: int = 3
    proxy_url: str | None = None
    transport: str = "direct"
    chrome_bridge_port: int = 8878
    chrome_bridge_token: str | None = field(default=None, repr=False)
    chrome_bridge_timeout_seconds: float = 60.0
    user_agent: str = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/136.0 Safari/537.36"
    )

    @classmethod
    def from_env(cls) -> "Settings":
        settings = cls(
            host=os.environ.get("SCHOLAR_WEB_HOST", "127.0.0.1").strip(),
            port=_integer("SCHOLAR_WEB_PORT", 8807),
            local_api_key=_optional_text(os.environ.get("SCHOLAR_WEB_LOCAL_API_KEY")),
            language=os.environ.get("SCHOLAR_WEB_LANGUAGE", "en").strip(),
            timeout_seconds=_positive_float("SCHOLAR_WEB_TIMEOUT_SECONDS", 20.0),
            cache_ttl_seconds=_positive_float(
                "SCHOLAR_WEB_CACHE_TTL_SECONDS", 900.0
            ),
            export_cache_ttl_seconds=_positive_float(
                "SCHOLAR_WEB_EXPORT_CACHE_TTL_SECONDS", 86_400.0
            ),
            requests_per_minute=_integer(
                "SCHOLAR_WEB_REQUESTS_PER_MINUTE", 6, minimum=1
            ),
            retry_attempts=_integer("SCHOLAR_WEB_RETRY_ATTEMPTS", 1),
            retry_backoff_seconds=_positive_float(
                "SCHOLAR_WEB_RETRY_BACKOFF_SECONDS", 1.0
            ),
            max_response_bytes=_integer(
                "SCHOLAR_WEB_MAX_RESPONSE_BYTES", 5 * 1024 * 1024, minimum=1024
            ),
            max_batch_size=_integer("SCHOLAR_WEB_MAX_BATCH_SIZE", 3, minimum=1),
            proxy_url=_optional_text(os.environ.get("SCHOLAR_WEB_PROXY")),
            transport=os.environ.get("SCHOLAR_WEB_TRANSPORT", "direct").strip(),
            chrome_bridge_port=_integer("SCHOLAR_CHROME_BRIDGE_PORT", 8878),
            chrome_bridge_token=_optional_text(
                os.environ.get("SCHOLAR_CHROME_BRIDGE_TOKEN")
            ),
            chrome_bridge_timeout_seconds=_positive_float(
                "SCHOLAR_CHROME_BRIDGE_TIMEOUT_SECONDS", 60.0
            ),
            user_agent=os.environ.get(
                "SCHOLAR_WEB_USER_AGENT",
                (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/136.0 Safari/537.36"
                ),
            ).strip(),
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        if self.host not in {"127.0.0.1", "localhost", "::1"}:
            raise ConfigurationError("Google Scholar API must bind to localhost")
        if not 0 <= self.port <= 65535:
            raise ConfigurationError("SCHOLAR_WEB_PORT must be between 0 and 65535")
        if not _LANGUAGE.fullmatch(self.language):
            raise ConfigurationError("SCHOLAR_WEB_LANGUAGE must be a BCP-47 tag")
        if self.requests_per_minute > 10:
            raise ConfigurationError(
                "SCHOLAR_WEB_REQUESTS_PER_MINUTE must not exceed 10"
            )
        if self.max_batch_size > 5:
            raise ConfigurationError("SCHOLAR_WEB_MAX_BATCH_SIZE must not exceed 5")
        if self.transport not in {"direct", "chrome"}:
            raise ConfigurationError(
                "SCHOLAR_WEB_TRANSPORT must be direct or chrome"
            )
        if not 0 < self.chrome_bridge_port <= 65535:
            raise ConfigurationError(
                "SCHOLAR_CHROME_BRIDGE_PORT must be between 1 and 65535"
            )
        if self.transport == "chrome" and (
            self.chrome_bridge_token is None
            or len(self.chrome_bridge_token) < 32
        ):
            raise ConfigurationError(
                "SCHOLAR_CHROME_BRIDGE_TOKEN must contain at least 32 characters "
                "when Chrome transport is enabled"
            )
        if not self.user_agent:
            raise ConfigurationError("SCHOLAR_WEB_USER_AGENT must not be empty")
