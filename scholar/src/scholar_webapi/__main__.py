"""Command-line entry point for the local Scholar adapter."""

from __future__ import annotations

import argparse
import json
import sys

from .client import ScholarClient
from .config import Settings
from .errors import ScholarWebError
from .serialization import (
    author_profile_dict,
    author_search_page_dict,
    citation_bundle_dict,
    citation_export_dict,
    paper_dict,
    profile_article_dict,
    search_page_dict,
)
from .server import serve


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="scholar-webapi",
        description=(
            "Unofficial personal-use adapter for public Google Scholar surfaces"
        ),
    )
    commands = parser.add_subparsers(dest="command")
    serve_parser = commands.add_parser(
        "serve",
        help="Start the localhost HTTP API",
    )
    serve_parser.add_argument(
        "--parent-pid",
        type=int,
        help="Exit automatically when this owning process exits",
    )
    commands.add_parser(
        "doctor",
        help="Run one public search and print non-content diagnostics",
    )

    search_parser = commands.add_parser("search", help="Search papers")
    search_parser.add_argument("query")
    search_parser.add_argument("--exact-phrase")
    search_parser.add_argument("--any", action="append", default=[])
    search_parser.add_argument("--exclude", action="append", default=[])
    search_parser.add_argument("--author", action="append", default=[])
    search_parser.add_argument("--publication")
    search_parser.add_argument("--year-from", type=int)
    search_parser.add_argument("--year-to", type=int)
    search_parser.add_argument(
        "--scope",
        choices=("anywhere", "title"),
        default="anywhere",
    )
    search_parser.add_argument(
        "--sort",
        choices=("relevance", "date"),
        default="relevance",
    )
    search_parser.add_argument("--exclude-patents", action="store_true")
    search_parser.add_argument("--exclude-citations", action="store_true")
    _page_arguments(search_parser)

    paper_parser = commands.add_parser("paper", help="Get one paper by result ID")
    paper_parser.add_argument("paper_id")

    cited_parser = commands.add_parser(
        "cited-by",
        help="Find papers citing a cluster",
    )
    cited_parser.add_argument("cluster_id")
    _page_arguments(cited_parser)

    related_parser = commands.add_parser(
        "related",
        help="Find related papers",
    )
    related_parser.add_argument("paper_id")
    _page_arguments(related_parser)

    versions_parser = commands.add_parser(
        "versions",
        help="List versions in a cluster",
    )
    versions_parser.add_argument("cluster_id")
    _page_arguments(versions_parser)

    citation_parser = commands.add_parser(
        "citation",
        help="Get formatted citations and export links",
    )
    citation_parser.add_argument("paper_id")
    citation_parser.add_argument("--position", type=int, default=0)

    export_parser = commands.add_parser(
        "export",
        help="Export BibTeX, EndNote, RefMan, or RefWorks",
    )
    export_parser.add_argument("paper_id")
    export_parser.add_argument(
        "format",
        choices=("bibtex", "endnote", "refman", "refworks"),
    )
    export_parser.add_argument("--position", type=int, default=0)

    authors_parser = commands.add_parser(
        "authors",
        help="Search public author profiles",
    )
    authors_parser.add_argument("query")
    authors_parser.add_argument("--next-token")

    author_parser = commands.add_parser(
        "author",
        help="Get a public author profile",
    )
    author_parser.add_argument("author_id")
    author_parser.add_argument("--start", type=int, default=0)
    author_parser.add_argument("--page-size", type=int, default=20)
    author_parser.add_argument(
        "--sort",
        choices=("citations", "year", "title"),
        default="citations",
    )

    article_parser = commands.add_parser(
        "profile-article",
        help="Get a public profile publication",
    )
    article_parser.add_argument("author_id")
    article_parser.add_argument("article_id")

    args = parser.parse_args(argv)
    command = args.command or "serve"
    try:
        settings = Settings.from_env()
        if command == "serve":
            parent_pid = getattr(args, "parent_pid", None)
            if parent_pid is not None and parent_pid <= 0:
                parser.error("--parent-pid must be a positive process ID")
            serve(settings, parent_pid=parent_pid)
            return 0
        client = ScholarClient(settings)
        if command == "doctor":
            page = client.search(
                "google scholar",
                page_size=1,
            )
            _print(
                {
                    "ok": True,
                    "language": settings.language,
                    "results_on_page": len(page.items),
                    "estimated_total_available": (
                        page.estimated_total is not None
                    ),
                    "account_session_used": False,
                    "paper_content_fetched": False,
                    "bulk_access_supported": False,
                }
            )
            return 0
        if command == "search":
            _print(
                search_page_dict(
                    client.search(
                        args.query,
                        exact_phrase=args.exact_phrase,
                        any_words=args.any,
                        exclude_words=args.exclude,
                        authors=args.author,
                        publication=args.publication,
                        year_from=args.year_from,
                        year_to=args.year_to,
                        scope=args.scope,
                        sort=args.sort,
                        include_patents=not args.exclude_patents,
                        include_citations=not args.exclude_citations,
                        start=args.start,
                        page_size=args.page_size,
                    )
                )
            )
        elif command == "paper":
            _print(paper_dict(client.paper(args.paper_id)))
        elif command == "cited-by":
            _print(
                search_page_dict(
                    client.cited_by(
                        args.cluster_id,
                        start=args.start,
                        page_size=args.page_size,
                    )
                )
            )
        elif command == "related":
            _print(
                search_page_dict(
                    client.related(
                        args.paper_id,
                        start=args.start,
                        page_size=args.page_size,
                    )
                )
            )
        elif command == "versions":
            _print(
                search_page_dict(
                    client.versions(
                        args.cluster_id,
                        start=args.start,
                        page_size=args.page_size,
                    )
                )
            )
        elif command == "citation":
            _print(
                citation_bundle_dict(
                    client.citation(
                        args.paper_id,
                        position=args.position,
                    )
                )
            )
        elif command == "export":
            _print(
                citation_export_dict(
                    client.export_citation(
                        args.paper_id,
                        args.format,
                        position=args.position,
                    )
                )
            )
        elif command == "authors":
            _print(
                author_search_page_dict(
                    client.search_authors(
                        args.query,
                        next_token=args.next_token,
                    )
                )
            )
        elif command == "author":
            _print(
                author_profile_dict(
                    client.author_profile(
                        args.author_id,
                        start=args.start,
                        page_size=args.page_size,
                        sort=args.sort,
                    )
                )
            )
        elif command == "profile-article":
            _print(
                profile_article_dict(
                    client.profile_article(
                        args.author_id,
                        args.article_id,
                    )
                )
            )
        else:
            raise AssertionError(f"unhandled command: {command}")
        return 0
    except ScholarWebError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


def _page_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--page-size", type=int, default=10)


def _print(value: object) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    raise SystemExit(main())
