"""Google News search-language construction and validation."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
import re
from urllib.parse import urlsplit

from .errors import ValidationError


_WHEN = re.compile(r"^[1-9][0-9]{0,3}[hdmy]$")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def build_search_query(
    query: str,
    *,
    exact_phrase: str | None = None,
    any_terms: Iterable[str] = (),
    exclude_terms: Iterable[str] = (),
    sources: Iterable[str] = (),
    sites: Iterable[str] = (),
    exclude_sites: Iterable[str] = (),
    location: str | None = None,
    when: str | None = None,
    after: date | str | None = None,
    before: date | str | None = None,
) -> str:
    base = _text("query", query, maximum=500)
    pieces = [base]
    if exact_phrase is not None:
        pieces.append(_quoted(_text("exact_phrase", exact_phrase, maximum=200)))
    alternatives = [_operator_value("any_terms", value) for value in any_terms]
    if alternatives:
        pieces.append("(" + " OR ".join(alternatives) + ")")
    pieces.extend(
        f"-{_operator_value('exclude_terms', value)}" for value in exclude_terms
    )
    pieces.extend(
        f"source:{_quoted(_text('sources', value, maximum=100))}" for value in sources
    )
    pieces.extend(f"site:{_domain(value)}" for value in sites)
    pieces.extend(f"-site:{_domain(value)}" for value in exclude_sites)
    if location is not None:
        pieces.append(f"location:{_quoted(_text('location', location, maximum=120))}")
    if when is not None and (after is not None or before is not None):
        raise ValidationError("when cannot be combined with after or before")
    if when is not None:
        normalized_when = when.strip().lower()
        if not _WHEN.fullmatch(normalized_when):
            raise ValidationError("when must look like 1h, 24h, 7d, 1m, or 1y")
        pieces.append(f"when:{normalized_when}")
    if after is not None:
        pieces.append(f"after:{_date_value('after', after)}")
    if before is not None:
        pieces.append(f"before:{_date_value('before', before)}")
    rendered = " ".join(pieces)
    if len(rendered) > 1_000:
        raise ValidationError("rendered search query exceeds 1000 characters")
    return rendered


def publication_query(identifier: str, *, by: str = "auto") -> str:
    value = _text("publication", identifier, maximum=200)
    if by not in {"auto", "name", "domain"}:
        raise ValidationError("publication selector must be auto, name, or domain")
    if by == "domain" or (by == "auto" and _looks_like_domain(value)):
        return f"site:{_domain(value)}"
    return f"source:{_quoted(value)}"


def local_query(location: str, *, query: str | None = None) -> str:
    prefix = _text("query", query, maximum=500) if query is not None else "news"
    return build_search_query(prefix, location=location)


def _text(name: str, value: str, *, maximum: int) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{name} must be a string")
    if _CONTROL.search(value):
        raise ValidationError(f"{name} contains control characters")
    normalized = " ".join(value.strip().split())
    if not normalized:
        raise ValidationError(f"{name} must not be empty")
    if len(normalized) > maximum:
        raise ValidationError(f"{name} exceeds {maximum} characters")
    return normalized


def _quoted(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _operator_value(name: str, value: str) -> str:
    normalized = _text(name, value, maximum=100)
    return _quoted(normalized) if " " in normalized else normalized


def _domain(value: str) -> str:
    normalized = _text("site", value, maximum=253).lower()
    if "://" in normalized:
        parsed = urlsplit(normalized)
        normalized = parsed.hostname or ""
    normalized = normalized.removeprefix("www.").rstrip(".")
    if not _looks_like_domain(normalized):
        raise ValidationError(f"invalid publication domain: {value}")
    return normalized


def _looks_like_domain(value: str) -> bool:
    if len(value) > 253 or "." not in value:
        return False
    labels = value.lower().removeprefix("www.").rstrip(".").split(".")
    return all(
        label
        and len(label) <= 63
        and re.fullmatch(r"[a-z0-9](?:[a-z0-9-]*[a-z0-9])?", label)
        for label in labels
    )


def _date_value(name: str, value: date | str) -> str:
    if isinstance(value, date):
        return value.isoformat()
    try:
        return date.fromisoformat(value.strip()).isoformat()
    except (AttributeError, ValueError) as exc:
        raise ValidationError(f"{name} must be an ISO date (YYYY-MM-DD)") from exc
