"""Stable public models independent of Google Scholar HTML and query parameters."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class SearchSort(StrEnum):
    RELEVANCE = "relevance"
    DATE = "date"


class SearchScope(StrEnum):
    ANYWHERE = "anywhere"
    TITLE = "title"


class ResultKind(StrEnum):
    ARTICLE = "article"
    CITATION = "citation"


class ProfileSort(StrEnum):
    CITATIONS = "citations"
    YEAR = "year"
    TITLE = "title"


class CitationFormat(StrEnum):
    BIBTEX = "bibtex"
    ENDNOTE = "endnote"
    REFMAN = "refman"
    REFWORKS = "refworks"


@dataclass(frozen=True, slots=True)
class AuthorReference:
    name: str
    profile_id: str | None = None
    profile_url: str | None = None


@dataclass(frozen=True, slots=True)
class AccessLink:
    label: str
    url: str
    source: str | None = None
    format: str | None = None


@dataclass(frozen=True, slots=True)
class ScholarPaper:
    id: str
    kind: ResultKind
    title: str
    result_url: str | None
    google_url: str
    authors: tuple[AuthorReference, ...]
    publication_info: str | None
    year: int | None
    snippet: str | None
    cluster_id: str | None
    cited_by_count: int | None
    cited_by_url: str | None
    related_url: str | None
    versions_count: int | None
    versions_url: str | None
    access_links: tuple[AccessLink, ...] = ()
    cached_url: str | None = None
    position: int = 0


@dataclass(frozen=True, slots=True)
class ScholarSearchPage:
    query: str
    google_url: str
    fetched_at: datetime
    items: tuple[ScholarPaper, ...]
    start: int
    page_size: int
    estimated_total: int | None = None
    next_start: int | None = None
    cached: bool = False


@dataclass(frozen=True, slots=True)
class SearchRequest:
    query: str
    exact_phrase: str | None = None
    any_words: tuple[str, ...] = ()
    exclude_words: tuple[str, ...] = ()
    authors: tuple[str, ...] = ()
    publication: str | None = None
    year_from: int | None = None
    year_to: int | None = None
    scope: str = "anywhere"
    sort: str = "relevance"
    include_patents: bool = True
    include_citations: bool = True
    start: int = 0
    page_size: int = 10


@dataclass(frozen=True, slots=True)
class AuthorSearchResult:
    id: str
    name: str
    profile_url: str
    affiliation: str | None
    verified_email_domain: str | None
    interests: tuple[str, ...]
    cited_by_count: int | None
    image_url: str | None = None


@dataclass(frozen=True, slots=True)
class AuthorSearchPage:
    query: str
    google_url: str
    fetched_at: datetime
    items: tuple[AuthorSearchResult, ...]
    next_token: str | None = None
    cached: bool = False


@dataclass(frozen=True, slots=True)
class CitationMetric:
    name: str
    all: int
    recent: int


@dataclass(frozen=True, slots=True)
class YearCount:
    year: int
    count: int


@dataclass(frozen=True, slots=True)
class ProfilePublication:
    id: str
    title: str
    detail_url: str
    authors: str | None
    publication: str | None
    year: int | None
    cited_by_count: int | None
    cited_by_url: str | None


@dataclass(frozen=True, slots=True)
class AuthorProfile:
    id: str
    name: str
    profile_url: str
    affiliation: str | None
    verified_email_domain: str | None
    homepage_url: str | None
    image_url: str | None
    interests: tuple[str, ...]
    metrics: tuple[CitationMetric, ...]
    citations_per_year: tuple[YearCount, ...]
    publications: tuple[ProfilePublication, ...]
    coauthors: tuple[AuthorReference, ...]
    start: int
    page_size: int
    has_more: bool
    fetched_at: datetime
    cached: bool = False


@dataclass(frozen=True, slots=True)
class ProfileArticle:
    id: str
    author_id: str
    title: str
    detail_url: str
    result_url: str | None
    fields: tuple[tuple[str, str], ...]
    description: str | None
    cited_by_count: int | None
    cited_by_url: str | None
    cluster_ids: tuple[str, ...]
    citations_per_year: tuple[YearCount, ...]
    access_links: tuple[AccessLink, ...]
    fetched_at: datetime
    cached: bool = False


@dataclass(frozen=True, slots=True)
class CitationBundle:
    paper_id: str
    formatted: tuple[tuple[str, str], ...]
    export_links: tuple[tuple[CitationFormat, str], ...]
    fetched_at: datetime
    cached: bool = False


@dataclass(frozen=True, slots=True)
class CitationExport:
    paper_id: str
    format: CitationFormat
    content: str
    source_url: str
    fetched_at: datetime
    cached: bool = False
