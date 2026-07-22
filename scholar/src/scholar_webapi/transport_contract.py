"""Owned transport contract for public Google Scholar use cases."""

from __future__ import annotations

from typing import Protocol

from .models import (
    AuthorProfile,
    AuthorSearchPage,
    CitationBundle,
    CitationExport,
    CitationFormat,
    ProfileArticle,
    ScholarSearchPage,
)


class ScholarTransport(Protocol):
    def search(
        self,
        params: dict[str, str],
        *,
        query: str,
        start: int,
    ) -> ScholarSearchPage: ...

    def search_authors(
        self,
        params: dict[str, str],
        *,
        query: str,
    ) -> AuthorSearchPage: ...

    def author_profile(
        self,
        params: dict[str, str],
        *,
        author_id: str,
        start: int,
        page_size: int,
    ) -> AuthorProfile: ...

    def profile_article(
        self,
        params: dict[str, str],
        *,
        author_id: str,
        citation_id: str,
    ) -> ProfileArticle: ...

    def citation_bundle(
        self,
        params: dict[str, str],
        *,
        paper_id: str,
    ) -> CitationBundle: ...

    def citation_export(
        self,
        bundle: CitationBundle,
        format: CitationFormat,
    ) -> CitationExport: ...
