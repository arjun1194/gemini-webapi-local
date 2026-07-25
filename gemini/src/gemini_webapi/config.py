"""Configuration and narrowly scoped cookie loading."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import re
import stat
from typing import Any

from .errors import ConfigurationError


_COOKIE_NAME = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")
_DEFAULT_COOKIE_PATH = Path("secrets/gemini-cookie.txt")
_DEFAULT_SYNC_TOKEN_PATH = Path("secrets/chrome-sync-token.txt")


def default_runtime_directory() -> Path:
    """Locate the paired runtime files without depending on the launch directory."""

    working_directory = Path.cwd().resolve()
    if (working_directory / "chrome-extension").is_dir():
        return working_directory

    try:
        source_checkout = Path(__file__).resolve().parents[2]
    except IndexError:
        return working_directory
    if (
        (source_checkout / "pyproject.toml").is_file()
        and (source_checkout / "chrome-extension").is_dir()
    ):
        return source_checkout
    return working_directory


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
    """Runtime settings. Cookie contents are deliberately excluded from repr."""

    cookie_file: Path | None = None
    cookie_header: str | None = field(default=None, repr=False)
    auth_user: str | None = None
    xsrf_token: str | None = field(default=None, repr=False)
    build_label: str | None = None
    host: str = "127.0.0.1"
    port: int = 8787
    local_api_key: str | None = field(default=None, repr=False)
    cookie_sync_token: str | None = field(default=None, repr=False)
    timeout_seconds: float = 180.0
    bootstrap_ttl_seconds: float = 300.0
    max_concurrency: int = 1
    proxy_url: str | None = None
    ip_family: str = "ipv4"
    language: str = "en"
    max_file_bytes: int = 20 * 1024 * 1024
    max_total_file_bytes: int = 64 * 1024 * 1024
    max_files: int = 64
    file_ttl_seconds: float = 86_400.0
    max_conversations: int = 32
    conversation_ttl_seconds: float = 28_800.0
    max_attachments_per_message: int = 8
    max_system_instruction_chars: int = 20_000

    @classmethod
    def from_env(cls) -> "Settings":
        runtime_directory = default_runtime_directory()
        default_cookie_file = runtime_directory / _DEFAULT_COOKIE_PATH
        default_sync_token_file = runtime_directory / _DEFAULT_SYNC_TOKEN_PATH
        cookie_file = _optional_text(os.environ.get("GEMINI_WEB_COOKIE_FILE"))
        cookie_header = _optional_text(os.environ.get("GEMINI_WEB_COOKIE"))
        if cookie_file and cookie_header:
            raise ConfigurationError(
                "Set only one of GEMINI_WEB_COOKIE_FILE or GEMINI_WEB_COOKIE"
            )
        if not cookie_file and not cookie_header:
            if default_cookie_file.is_file():
                cookie_file = str(default_cookie_file)
        cookie_sync_token = _optional_text(
            os.environ.get("GEMINI_WEB_COOKIE_SYNC_TOKEN")
        )
        if not cookie_sync_token:
            if default_sync_token_file.is_file():
                try:
                    cookie_sync_token = _optional_text(
                        default_sync_token_file.read_text(encoding="utf-8")
                    )
                except OSError as exc:
                    raise ConfigurationError(
                        f"Could not read cookie sync token: {default_sync_token_file}"
                    ) from exc
        if not cookie_file and not cookie_header and cookie_sync_token:
            cookie_file = str(default_cookie_file)
        settings = cls(
            cookie_file=Path(cookie_file).expanduser() if cookie_file else None,
            cookie_header=cookie_header,
            auth_user=_optional_text(os.environ.get("GEMINI_WEB_AUTH_USER")),
            xsrf_token=_optional_text(os.environ.get("GEMINI_WEB_XSRF_TOKEN")),
            build_label=_optional_text(os.environ.get("GEMINI_WEB_BUILD_LABEL")),
            host=os.environ.get("GEMINI_WEB_HOST", "127.0.0.1").strip(),
            port=_positive_int("GEMINI_WEB_PORT", 8787),
            local_api_key=_optional_text(os.environ.get("GEMINI_WEB_LOCAL_API_KEY")),
            cookie_sync_token=cookie_sync_token,
            timeout_seconds=_positive_float("GEMINI_WEB_TIMEOUT_SECONDS", 180.0),
            bootstrap_ttl_seconds=_positive_float(
                "GEMINI_WEB_BOOTSTRAP_TTL_SECONDS", 300.0
            ),
            max_concurrency=_positive_int("GEMINI_WEB_MAX_CONCURRENCY", 1),
            proxy_url=_optional_text(os.environ.get("GEMINI_WEB_PROXY")),
            ip_family=os.environ.get("GEMINI_WEB_IP_FAMILY", "ipv4").strip().lower(),
            language=os.environ.get("GEMINI_WEB_LANGUAGE", "en").strip() or "en",
            max_file_bytes=_positive_int(
                "GEMINI_WEB_MAX_FILE_BYTES", 20 * 1024 * 1024
            ),
            max_total_file_bytes=_positive_int(
                "GEMINI_WEB_MAX_TOTAL_FILE_BYTES", 64 * 1024 * 1024
            ),
            max_files=_positive_int("GEMINI_WEB_MAX_FILES", 64),
            file_ttl_seconds=_positive_float(
                "GEMINI_WEB_FILE_TTL_SECONDS", 86_400.0
            ),
            max_conversations=_positive_int("GEMINI_WEB_MAX_CONVERSATIONS", 32),
            conversation_ttl_seconds=_positive_float(
                "GEMINI_WEB_CONVERSATION_TTL_SECONDS", 28_800.0
            ),
            max_attachments_per_message=_positive_int(
                "GEMINI_WEB_MAX_ATTACHMENTS_PER_MESSAGE", 8
            ),
            max_system_instruction_chars=_positive_int(
                "GEMINI_WEB_MAX_SYSTEM_INSTRUCTION_CHARS", 20_000
            ),
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        if not self.cookie_file and not self.cookie_header:
            raise ConfigurationError(
                "Gemini cookies are required. Set GEMINI_WEB_COOKIE_FILE "
                "(preferred) or GEMINI_WEB_COOKIE."
            )
        if (
            self.cookie_file
            and not self.cookie_file.is_file()
            and self.cookie_sync_token is None
        ):
            raise ConfigurationError(f"Cookie file does not exist: {self.cookie_file}")
        if self.auth_user is not None and not self.auth_user.isdigit():
            raise ConfigurationError("GEMINI_WEB_AUTH_USER must be a non-negative integer")
        if not (1 <= self.port <= 65535):
            raise ConfigurationError("GEMINI_WEB_PORT must be between 1 and 65535")
        if self.host not in {"127.0.0.1", "localhost", "::1"}:
            raise ConfigurationError("Gemini Web API must bind to localhost")
        if self.cookie_sync_token is not None and len(self.cookie_sync_token) < 32:
            raise ConfigurationError(
                "GEMINI_WEB_COOKIE_SYNC_TOKEN must contain at least 32 characters"
            )
        if self.ip_family not in {"auto", "ipv4"}:
            raise ConfigurationError(
                "GEMINI_WEB_IP_FAMILY must be auto or ipv4"
            )
        if self.max_total_file_bytes < self.max_file_bytes:
            raise ConfigurationError(
                "GEMINI_WEB_MAX_TOTAL_FILE_BYTES must be at least GEMINI_WEB_MAX_FILE_BYTES"
            )

    def cookie_file_is_private(self) -> bool:
        if not self.cookie_file:
            return True
        if not self.cookie_file.exists():
            return True
        mode = stat.S_IMODE(self.cookie_file.stat().st_mode)
        return mode & (stat.S_IRWXG | stat.S_IRWXO) == 0


@dataclass(frozen=True, slots=True)
class CookieMaterial:
    header: str
    sapisid: str | None
    pairs: tuple[tuple[str, str], ...]

    def __repr__(self) -> str:
        return (
            "CookieMaterial(header='<redacted>', sapisid='<redacted>', "
            f"pairs=<redacted:{len(self.pairs)}>)"
        )


def load_cookie_material(settings: Settings) -> CookieMaterial:
    if settings.cookie_header:
        return parse_cookie_text(settings.cookie_header)
    assert settings.cookie_file is not None
    if not settings.cookie_file.exists() and settings.cookie_sync_token is not None:
        # A paired portable server must be able to bind its loopback sync route
        # before Chrome has delivered the first session. No upstream request is
        # usable until replace_cookies persists the first validated payload.
        return CookieMaterial(header="", sapisid=None, pairs=())
    try:
        text = settings.cookie_file.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigurationError(f"Could not read cookie file: {settings.cookie_file}") from exc
    return parse_cookie_text(text)


def parse_cookie_text(text: str) -> CookieMaterial:
    """Accept a raw Cookie header, JSON export, or Netscape cookie file."""

    stripped = text.strip()
    if not stripped:
        raise ConfigurationError("Cookie input is empty")

    pairs: list[tuple[str, str]]
    if stripped.startswith(("{", "[")):
        try:
            value = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise ConfigurationError("Cookie JSON is invalid") from exc
        pairs = _pairs_from_json(value)
    elif "\t" in stripped or stripped.startswith("# Netscape HTTP Cookie File"):
        pairs = _pairs_from_netscape(stripped)
    else:
        if "\r" in stripped or "\n" in stripped:
            raise ConfigurationError("Raw Cookie header must be a single line")
        pairs = []
        for item in stripped.split(";"):
            item = item.strip()
            if not item:
                continue
            if "=" not in item:
                raise ConfigurationError("Malformed cookie pair")
            pairs.append(tuple(item.split("=", 1)))  # type: ignore[arg-type]

    if not pairs:
        raise ConfigurationError("No Gemini/Google cookies were found")
    _validate_cookie_pairs(pairs)
    header = "; ".join(f"{name}={value}" for name, value in pairs)
    by_name = dict(pairs)
    sapisid = by_name.get("SAPISID") or by_name.get("__Secure-3PAPISID")
    return CookieMaterial(header=header, sapisid=sapisid, pairs=tuple(pairs))


def _pairs_from_json(value: Any) -> list[tuple[str, str]]:
    if isinstance(value, dict) and isinstance(value.get("cookie"), str):
        return list(_split_cookie_header(value["cookie"]))
    records = value.get("cookies") if isinstance(value, dict) else value
    if not isinstance(records, list):
        raise ConfigurationError("Cookie JSON must be an export list or contain 'cookie'")
    pairs: list[tuple[str, str]] = []
    for record in records:
        if not isinstance(record, dict):
            continue
        domain = str(record.get("domain", ""))
        if domain and not _is_google_domain(domain):
            continue
        name = record.get("name")
        value = record.get("value")
        if isinstance(name, str) and isinstance(value, str):
            pairs.append((name, value))
    return pairs


def _pairs_from_netscape(text: str) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or (line.startswith("#") and not line.startswith("#HttpOnly_")):
            continue
        if line.startswith("#HttpOnly_"):
            line = line.removeprefix("#HttpOnly_")
        fields = line.split("\t")
        if len(fields) != 7:
            continue
        domain, _, _, _, _, name, value = fields
        if _is_google_domain(domain):
            pairs.append((name, value))
    return pairs


def _split_cookie_header(header: str) -> list[tuple[str, str]]:
    if "\r" in header or "\n" in header:
        raise ConfigurationError("Cookie header contains a newline")
    pairs: list[tuple[str, str]] = []
    for item in header.split(";"):
        item = item.strip()
        if not item:
            continue
        if "=" not in item:
            raise ConfigurationError("Malformed cookie pair")
        name, value = item.split("=", 1)
        pairs.append((name, value))
    return pairs


def _is_google_domain(domain: str) -> bool:
    normalized = domain.lstrip(".").lower()
    return normalized == "google.com" or normalized.endswith(".google.com")


def _validate_cookie_pairs(pairs: list[tuple[str, str]]) -> None:
    for name, value in pairs:
        if not _COOKIE_NAME.fullmatch(name):
            raise ConfigurationError("Cookie input contains an invalid cookie name")
        if ";" in value or any(
            ord(character) < 0x20 or ord(character) == 0x7F
            for character in value
        ):
            raise ConfigurationError("Cookie input contains an invalid cookie value")
