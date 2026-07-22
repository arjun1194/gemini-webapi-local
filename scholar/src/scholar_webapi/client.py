"""High-level Google Scholar use cases over the owned transport contract."""

from __future__ import annotations

from collections.abc import Iterable
import re

from .config import Settings
from .errors import ProtocolError, ValidationError
from .models import (
    AuthorProfile,
    AuthorSearchPage,
    CitationBundle,
    CitationExport,
    CitationFormat,
    ProfileArticle,
    ScholarPaper,
    ScholarSearchPage,
    SearchRequest,
    SearchScope,
    SearchSort,
)
from .query import (
    author_profile_params,
    build_search_params,
    citation_id,
    numeric_id,
    profile_id,
    relation_params,
    result_id,
)
from .transport_contract import ScholarTransport
from .transport import GoogleScholarTransport


class ScholarClient:
    """Typed, read-only client for public Google Scholar surfaces."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        transport: ScholarTransport | None = None,
    ) -> None:
        self.settings = settings or Settings.from_env()
        self.settings.validate()
        self.transport = transport or GoogleScholarTransport(self.settings)

    def search(
        self,
        query: str,
        *,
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
    ) -> ScholarSearchPage:
        params = build_search_params(
            query,
            language=self.settings.language,
            exact_phrase=exact_phrase,
            any_words=any_words,
            exclude_words=exclude_words,
            authors=authors,
            publication=publication,
            year_from=year_from,
            year_to=year_to,
            scope=scope,
            sort=sort,
            include_patents=include_patents,
            include_citations=include_citations,
            start=start,
            page_size=page_size,
        )
        return self.transport.search(params, query=query, start=start)

    def batch_search(
        self,
        requests: Iterable[SearchRequest],
    ) -> tuple[ScholarSearchPage, ...]:
        values = tuple(requests)
        if not values:
            raise ValidationError("batch search requires at least one request")
        if len(values) > self.settings.max_batch_size:
            raise ValidationError(
                f"batch search accepts at most {self.settings.max_batch_size} requests"
            )
        return tuple(
            self.search(
                request.query,
                exact_phrase=request.exact_phrase,
                any_words=request.any_words,
                exclude_words=request.exclude_words,
                authors=request.authors,
                publication=request.publication,
                year_from=request.year_from,
                year_to=request.year_to,
                scope=request.scope,
                sort=request.sort,
                include_patents=request.include_patents,
                include_citations=request.include_citations,
                start=request.start,
                page_size=request.page_size,
            )
            for request in values
        )

    def paper(self, paper_id: str) -> ScholarPaper:
        identifier = result_id(paper_id)
        params = {
            "q": f"info:{identifier}:scholar.google.com/",
            "hl": self.settings.language,
            "num": "10",
        }
        page = self.transport.search(
            params,
            query=f"info:{identifier}",
            start=0,
        )
        if not page.items:
            raise ProtocolError("Google Scholar did not return the requested paper")
        exact = next((paper for paper in page.items if paper.id == identifier), None)
        return exact or page.items[0]

    def cited_by(
        self,
        cluster_id: str | int,
        *,
        start: int = 0,
        page_size: int = 10,
    ) -> ScholarSearchPage:
        identifier = numeric_id("cluster_id", cluster_id)
        return self._relation(
            relation_params(
                language=self.settings.language,
                start=start,
                page_size=page_size,
                cluster_id=identifier,
            ),
            query=f"cited_by:{identifier}",
            start=start,
        )

    def related(
        self,
        paper_id: str,
        *,
        start: int = 0,
        page_size: int = 10,
    ) -> ScholarSearchPage:
        identifier = result_id(paper_id)
        return self._relation(
            relation_params(
                language=self.settings.language,
                start=start,
                page_size=page_size,
                related_id=identifier,
            ),
            query=f"related:{identifier}",
            start=start,
        )

    def versions(
        self,
        cluster_id: str | int,
        *,
        start: int = 0,
        page_size: int = 10,
    ) -> ScholarSearchPage:
        identifier = numeric_id("cluster_id", cluster_id)
        return self._relation(
            relation_params(
                language=self.settings.language,
                start=start,
                page_size=page_size,
                cluster_id=identifier,
                versions=True,
            ),
            query=f"versions:{identifier}",
            start=start,
        )

    def citation(
        self,
        paper_id: str,
        *,
        position: int = 0,
    ) -> CitationBundle:
        identifier = result_id(paper_id)
        if isinstance(position, bool) or not isinstance(position, int) or not 0 <= position <= 19:
            raise ValidationError("position must be between 0 and 19")
        params = {
            "q": f"info:{identifier}:scholar.google.com/",
            "output": "cite",
            "scirp": str(position),
            "hl": self.settings.language,
        }
        return self.transport.citation_bundle(params, paper_id=identifier)

    def export_citation(
        self,
        paper_id: str,
        format: CitationFormat | str,
        *,
        position: int = 0,
    ) -> CitationExport:
        try:
            normalized = CitationFormat(str(format).lower())
        except ValueError as exc:
            allowed = ", ".join(item.value for item in CitationFormat)
            raise ValidationError(f"format must be one of: {allowed}") from exc
        bundle = self.citation(paper_id, position=position)
        return self.transport.citation_export(bundle, normalized)

    def search_authors(
        self,
        query: str,
        *,
        next_token: str | None = None,
    ) -> AuthorSearchPage:
        normalized = _text("query", query, maximum=300)
        params = {
            "view_op": "search_authors",
            "mauthors": normalized,
            "hl": self.settings.language,
        }
        if next_token is not None:
            if not re.fullmatch(r"[A-Za-z0-9_-]{4,512}", next_token):
                raise ValidationError("next_token is malformed")
            params["after_author"] = next_token
        return self.transport.search_authors(params, query=normalized)

    def author_profile(
        self,
        author_id: str,
        *,
        start: int = 0,
        page_size: int = 20,
        sort: str = "citations",
    ) -> AuthorProfile:
        identifier = profile_id(author_id)
        params = author_profile_params(
            identifier,
            language=self.settings.language,
            start=start,
            page_size=page_size,
            sort=sort,
        )
        return self.transport.author_profile(
            params,
            author_id=identifier,
            start=start,
            page_size=page_size,
        )

    def profile_article(
        self,
        author_id: str,
        article_id: str,
    ) -> ProfileArticle:
        author = profile_id(author_id)
        identifier = (
            article_id if ":" in article_id else f"{author}:{article_id}"
        )
        identifier = citation_id(identifier, author_id=author)
        params = {
            "view_op": "view_citation",
            "hl": self.settings.language,
            "user": author,
            "citation_for_view": identifier,
        }
        return self.transport.profile_article(
            params,
            author_id=author,
            citation_id=identifier,
        )

    def _relation(
        self,
        params: dict[str, str],
        *,
        query: str,
        start: int,
    ) -> ScholarSearchPage:
        return self.transport.search(params, query=query, start=start)


def _text(name: str, value: str, *, maximum: int) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"{name} must be a string")
    normalized = " ".join(value.strip().split())
    if not normalized:
        raise ValidationError(f"{name} must not be empty")
    if len(normalized) > maximum or any(ord(character) < 32 for character in normalized):
        raise ValidationError(f"{name} is invalid or exceeds {maximum} characters")
    return normalized
