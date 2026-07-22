"""Google Scholar search query construction and validation."""

from __future__ import annotations

from collections.abc import Iterable
import re

from .errors import ValidationError
from .models import SearchScope, SearchSort


_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def build_search_params(
    query: str,
    *,
    language: str,
    exact_phrase: str | None = None,
    any_words: Iterable[str] = (),
    exclude_words: Iterable[str] = (),
    authors: Iterable[str] = (),
    publication: str | None = None,
    year_from: int | None = None,
    year_to: int | None = None,
    scope: SearchScope | str = SearchScope.ANYWHERE,
    sort: SearchSort | str = SearchSort.RELEVANCE,
    include_patents: bool = True,
    include_citations: bool = True,
    start: int = 0,
    page_size: int = 10,
) -> dict[str, str]:
    normalized_scope = _enum(SearchScope, scope, "scope")
    normalized_sort = _enum(SearchSort, sort, "sort")
    _page(start, page_size)
    if year_from is not None:
        _year("year_from", year_from)
    if year_to is not None:
        _year("year_to", year_to)
    if year_from is not None and year_to is not None and year_from > year_to:
        raise ValidationError("year_from must not be later than year_to")
    params = {
        "hl": language,
        "as_sdt": "0,5" if include_patents else "1,5",
        "as_vis": "0" if include_citations else "1",
        "start": str(start),
        "num": str(page_size),
        "as_q": _text("query", query, maximum=500),
        "as_occt": "title" if normalized_scope is SearchScope.TITLE else "any",
    }
    if exact_phrase is not None:
        params["as_epq"] = _text("exact_phrase", exact_phrase, maximum=300)
    any_values = _values("any_words", any_words)
    if any_values:
        params["as_oq"] = " ".join(any_values)
    excluded = _values("exclude_words", exclude_words)
    if excluded:
        params["as_eq"] = " ".join(excluded)
    author_values = _values("authors", authors, maximum=200)
    if author_values:
        params["as_sauthors"] = " ".join(author_values)
    if publication is not None:
        params["as_publication"] = _text(
            "publication", publication, maximum=300
        )
    if year_from is not None:
        params["as_ylo"] = str(year_from)
    if year_to is not None:
        params["as_yhi"] = str(year_to)
    if normalized_sort is SearchSort.DATE:
        params["scisbd"] = "1"
    return params


def relation_params(
    *,
    language: str,
    start: int,
    page_size: int,
    cluster_id: str | None = None,
    related_id: str | None = None,
    versions: bool = False,
) -> dict[str, str]:
    _page(start, page_size)
    params = {
        "hl": language,
        "start": str(start),
        "num": str(page_size),
        "as_sdt": "0,5",
    }
    if related_id is not None:
        params["q"] = f"related:{result_id(related_id)}:scholar.google.com/"
    elif cluster_id is not None:
        key = "cluster" if versions else "cites"
        params[key] = numeric_id("cluster_id", cluster_id)
    else:
        raise AssertionError("one relation identifier is required")
    return params


def author_profile_params(
    author_id: str,
    *,
    language: str,
    start: int,
    page_size: int,
    sort: str,
) -> dict[str, str]:
    _page(start, page_size, maximum_start=10_000, maximum_size=100)
    sort_values = {"citations": "citedby", "year": "pubdate", "title": "title"}
    if sort not in sort_values:
        raise ValidationError("profile sort must be citations, year, or title")
    return {
        "hl": language,
        "user": profile_id(author_id),
        "cstart": str(start),
        "pagesize": str(page_size),
        "sortby": sort_values[sort],
    }


def profile_id(value: str) -> str:
    normalized = _text("author_id", value, maximum=64)
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,64}", normalized):
        raise ValidationError("author_id is malformed")
    return normalized


def result_id(value: str) -> str:
    normalized = _text("paper_id", value, maximum=128)
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,128}", normalized):
        raise ValidationError("paper_id is malformed")
    return normalized


def citation_id(value: str, *, author_id: str | None = None) -> str:
    normalized = _text("citation_id", value, maximum=160)
    if not re.fullmatch(r"[A-Za-z0-9_-]{6,64}:[A-Za-z0-9_-]{4,96}", normalized):
        raise ValidationError("citation_id is malformed")
    if author_id is not None and not normalized.startswith(profile_id(author_id) + ":"):
        raise ValidationError("citation_id does not belong to author_id")
    return normalized


def numeric_id(name: str, value: str | int) -> str:
    normalized = str(value).strip()
    if not re.fullmatch(r"[0-9]{1,40}", normalized):
        raise ValidationError(f"{name} must be a numeric Google Scholar identifier")
    return normalized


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


def _values(
    name: str,
    values: Iterable[str],
    *,
    maximum: int = 100,
) -> tuple[str, ...]:
    normalized = tuple(_text(name, value, maximum=maximum) for value in values)
    if len(normalized) > 20:
        raise ValidationError(f"{name} accepts at most 20 values")
    return normalized


def _enum(kind, value, name: str):
    try:
        return kind(str(value).lower())
    except ValueError as exc:
        allowed = ", ".join(item.value for item in kind)
        raise ValidationError(f"{name} must be one of: {allowed}") from exc


def _page(
    start: int,
    page_size: int,
    *,
    maximum_start: int = 990,
    maximum_size: int = 20,
) -> None:
    if isinstance(start, bool) or not isinstance(start, int) or start < 0:
        raise ValidationError("start must be a non-negative integer")
    if start > maximum_start:
        raise ValidationError(f"start must not exceed {maximum_start}")
    if isinstance(page_size, bool) or not isinstance(page_size, int):
        raise ValidationError("page_size must be an integer")
    if not 1 <= page_size <= maximum_size:
        raise ValidationError(f"page_size must be between 1 and {maximum_size}")


def _year(name: str, value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or not 1000 <= value <= 3000:
        raise ValidationError(f"{name} must be a four-digit year")
