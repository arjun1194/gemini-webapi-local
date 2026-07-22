"""Command-line entry point."""

from __future__ import annotations

import argparse
import json
import sys

from .client import NewsClient
from .config import Settings
from .errors import NewsWebError
from .serialization import feed_page_dict, resolution_dict
from .server import serve


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="news-webapi",
        description="Unofficial personal-use adapter for public Google News feeds",
    )
    subparsers = parser.add_subparsers(dest="command")
    serve_parser = subparsers.add_parser("serve", help="Start the localhost HTTP API")
    serve_parser.add_argument(
        "--parent-pid",
        type=int,
        help="Exit automatically when this owning process exits",
    )
    subparsers.add_parser(
        "doctor",
        help="Fetch one public feed and print only non-content diagnostics",
    )
    top_parser = subparsers.add_parser("top", help="Fetch top stories")
    _page_arguments(top_parser)
    search_parser = subparsers.add_parser("search", help="Search Google News")
    search_parser.add_argument("query")
    search_parser.add_argument("--when")
    search_parser.add_argument("--after")
    search_parser.add_argument("--before")
    search_parser.add_argument("--source", action="append", default=[])
    search_parser.add_argument("--site", action="append", default=[])
    search_parser.add_argument("--location")
    _page_arguments(search_parser)
    topic_parser = subparsers.add_parser("topic", help="Fetch a named topic")
    topic_parser.add_argument("topic")
    _page_arguments(topic_parser)
    publication_parser = subparsers.add_parser(
        "publication",
        help="Fetch articles from a publisher name or domain",
    )
    publication_parser.add_argument("identifier")
    publication_parser.add_argument("--by", choices=("auto", "name", "domain"), default="auto")
    _page_arguments(publication_parser)
    local_parser = subparsers.add_parser("local", help="Fetch local news")
    local_parser.add_argument("location")
    local_parser.add_argument("--query")
    _page_arguments(local_parser)
    story_parser = subparsers.add_parser(
        "story",
        help="Fetch full coverage for an opaque story ID",
    )
    story_parser.add_argument("story_id")
    _page_arguments(story_parser)
    resolve_parser = subparsers.add_parser(
        "resolve",
        help="Resolve a Google News article ID or URL to the publisher URL",
    )
    resolve_parser.add_argument("article")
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
        client = NewsClient(settings)
        if command == "doctor":
            page = client.top_stories(limit=1)
            print(
                json.dumps(
                    {
                        "ok": True,
                        "edition": settings.locale.edition,
                        "language": settings.locale.language,
                        "country": settings.locale.country,
                        "feed_items": page.total,
                        "last_built_at": (
                            page.last_built_at.isoformat() if page.last_built_at else None
                        ),
                        "publisher_content_fetched": False,
                        "account_session_used": False,
                    },
                    indent=2,
                )
            )
            return 0
        if command == "resolve":
            print(
                json.dumps(
                    resolution_dict(client.resolve_article(args.article)),
                    ensure_ascii=False,
                    indent=2,
                )
            )
            return 0
        options = {
            "limit": args.limit,
            "offset": args.offset,
            "sort": args.sort,
            "resolve_urls": args.resolve_urls,
        }
        if command == "top":
            page = client.top_stories(**options)
        elif command == "search":
            page = client.search(
                args.query,
                when=args.when,
                after=args.after,
                before=args.before,
                sources=args.source,
                sites=args.site,
                location=args.location,
                **options,
            )
        elif command == "topic":
            page = client.topic(args.topic, **options)
        elif command == "publication":
            page = client.publication(args.identifier, by=args.by, **options)
        elif command == "local":
            page = client.local(args.location, query=args.query, **options)
        elif command == "story":
            page = client.full_coverage(args.story_id, **options)
        else:
            raise AssertionError(f"unhandled command: {command}")
        print(json.dumps(feed_page_dict(page), ensure_ascii=False, indent=2))
        return 0
    except NewsWebError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


def _page_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--sort", choices=("feed", "published_at"), default="feed")
    parser.add_argument("--resolve-urls", action="store_true")


if __name__ == "__main__":
    raise SystemExit(main())
