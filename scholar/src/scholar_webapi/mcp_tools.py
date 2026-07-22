"""MCP tool definitions over the stable ScholarClient boundary."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .client import ScholarClient
from .models import SearchRequest
from .serialization import (
    author_profile_dict,
    author_search_page_dict,
    citation_bundle_dict,
    citation_export_dict,
    paper_dict,
    profile_article_dict,
    search_page_dict,
)


JsonObject = dict[str, Any]


@dataclass(frozen=True, slots=True)
class Tool:
    name: str
    title: str
    description: str
    input_schema: JsonObject
    handler: Callable[[JsonObject], object]

    def definition(self) -> JsonObject:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "inputSchema": self.input_schema,
            "annotations": {
                "readOnlyHint": True,
                "destructiveHint": False,
                "idempotentHint": True,
                "openWorldHint": True,
            },
        }


class ScholarTools:
    """Read-only MCP adapter; transport and HTML protocols remain elsewhere."""

    def __init__(self, client: ScholarClient) -> None:
        self.client = client
        self._tools = {tool.name: tool for tool in self._build_tools()}

    def definitions(self) -> list[JsonObject]:
        return [tool.definition() for tool in self._tools.values()]

    def call(self, name: str, arguments: JsonObject) -> object:
        try:
            tool = self._tools[name]
        except KeyError as exc:
            raise ValueError(f"unknown tool: {name}") from exc
        if not isinstance(arguments, dict):
            raise ValueError("tool arguments must be an object")
        return tool.handler(arguments)

    def _build_tools(self) -> tuple[Tool, ...]:
        paging = {
            "start": {
                "type": "integer",
                "minimum": 0,
                "maximum": 990,
                "default": 0,
            },
            "page_size": {
                "type": "integer",
                "minimum": 1,
                "maximum": 20,
                "default": 10,
            },
        }
        identifier = {
            "type": "string",
            "minLength": 6,
            "maxLength": 128,
            "pattern": "^[A-Za-z0-9_-]+$",
        }
        cluster = {
            "type": "string",
            "pattern": "^[0-9]+$",
        }
        return (
            Tool(
                "scholar_search",
                "Search Google Scholar",
                (
                    "Search public research-paper results with phrase, author, "
                    "publication, year, title-only, patent, citation, and sort filters."
                ),
                _schema(
                    {
                        "query": {"type": "string", "minLength": 1},
                        "exact_phrase": {"type": "string"},
                        "any_words": _strings(),
                        "exclude_words": _strings(),
                        "authors": _strings(),
                        "publication": {"type": "string"},
                        "year_from": {
                            "type": "integer",
                            "minimum": 1000,
                            "maximum": 3000,
                        },
                        "year_to": {
                            "type": "integer",
                            "minimum": 1000,
                            "maximum": 3000,
                        },
                        "scope": {
                            "type": "string",
                            "enum": ["anywhere", "title"],
                            "default": "anywhere",
                        },
                        "sort": {
                            "type": "string",
                            "enum": ["relevance", "date"],
                            "default": "relevance",
                        },
                        "include_patents": {
                            "type": "boolean",
                            "default": True,
                        },
                        "include_citations": {
                            "type": "boolean",
                            "default": True,
                        },
                        **paging,
                    },
                    required=("query",),
                ),
                self._search,
            ),
            Tool(
                "scholar_batch_search",
                "Batch search Google Scholar",
                "Run a small configured maximum of independent paper searches.",
                _schema(
                    {
                        "requests": {
                            "type": "array",
                            "minItems": 1,
                            "maxItems": 5,
                            "items": {"type": "object"},
                        }
                    },
                    required=("requests",),
                ),
                self._batch_search,
            ),
            Tool(
                "scholar_paper",
                "Get Google Scholar paper",
                "Look up one paper by the result ID returned by scholar_search.",
                _schema({"paper_id": identifier}, required=("paper_id",)),
                self._paper,
            ),
            Tool(
                "scholar_cited_by",
                "Find citing papers",
                "Find public Scholar results that cite a numeric paper cluster.",
                _schema(
                    {"cluster_id": cluster, **paging},
                    required=("cluster_id",),
                ),
                self._cited_by,
            ),
            Tool(
                "scholar_related",
                "Find related papers",
                "Find papers Scholar considers related to a result ID.",
                _schema(
                    {"paper_id": identifier, **paging},
                    required=("paper_id",),
                ),
                self._related,
            ),
            Tool(
                "scholar_versions",
                "List paper versions",
                "List versions grouped into a numeric Scholar cluster.",
                _schema(
                    {"cluster_id": cluster, **paging},
                    required=("cluster_id",),
                ),
                self._versions,
            ),
            Tool(
                "scholar_citation",
                "Get formatted paper citations",
                "Get MLA, APA, Chicago, Harvard, Vancouver, and export links.",
                _schema(
                    {
                        "paper_id": identifier,
                        "position": {
                            "type": "integer",
                            "minimum": 0,
                            "maximum": 19,
                            "default": 0,
                        },
                    },
                    required=("paper_id",),
                ),
                self._citation,
            ),
            Tool(
                "scholar_export_citation",
                "Export paper citation",
                "Fetch a signed BibTeX, EndNote, RefMan, or RefWorks export.",
                _schema(
                    {
                        "paper_id": identifier,
                        "format": {
                            "type": "string",
                            "enum": [
                                "bibtex",
                                "endnote",
                                "refman",
                                "refworks",
                            ],
                        },
                        "position": {
                            "type": "integer",
                            "minimum": 0,
                            "maximum": 19,
                            "default": 0,
                        },
                    },
                    required=("paper_id", "format"),
                ),
                self._export,
            ),
            Tool(
                "scholar_search_authors",
                "Search Scholar authors",
                (
                    "Search public Scholar profiles. Scholar may redirect this "
                    "surface to Google sign-in; the tool will report that explicitly."
                ),
                _schema(
                    {
                        "query": {"type": "string", "minLength": 1},
                        "next_token": {"type": "string"},
                    },
                    required=("query",),
                ),
                self._search_authors,
            ),
            Tool(
                "scholar_author_profile",
                "Get Scholar author profile",
                (
                    "Get public author identity, metrics, yearly citations, "
                    "coauthors, and publications."
                ),
                _schema(
                    {
                        "author_id": identifier,
                        "start": {
                            "type": "integer",
                            "minimum": 0,
                            "default": 0,
                        },
                        "page_size": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 100,
                            "default": 20,
                        },
                        "sort": {
                            "type": "string",
                            "enum": ["citations", "year", "title"],
                            "default": "citations",
                        },
                    },
                    required=("author_id",),
                ),
                self._author_profile,
            ),
            Tool(
                "scholar_profile_article",
                "Get profile publication detail",
                (
                    "Get full bibliographic fields and citation history for a "
                    "public profile publication."
                ),
                _schema(
                    {
                        "author_id": identifier,
                        "article_id": {
                            "type": "string",
                            "minLength": 4,
                            "maxLength": 160,
                        },
                    },
                    required=("author_id", "article_id"),
                ),
                self._profile_article,
            ),
        )

    def _paging(self, args: JsonObject) -> JsonObject:
        return {
            key: args[key]
            for key in ("start", "page_size")
            if key in args
        }

    def _search(self, args: JsonObject) -> object:
        values = dict(args)
        query = values.pop("query")
        return search_page_dict(self.client.search(query, **values))

    def _batch_search(self, args: JsonObject) -> object:
        requests = tuple(_request(value) for value in args["requests"])
        return {
            "object": "list",
            "data": [
                search_page_dict(page)
                for page in self.client.batch_search(requests)
            ],
        }

    def _paper(self, args: JsonObject) -> object:
        return paper_dict(self.client.paper(args["paper_id"]))

    def _cited_by(self, args: JsonObject) -> object:
        return search_page_dict(
            self.client.cited_by(
                args["cluster_id"],
                **self._paging(args),
            )
        )

    def _related(self, args: JsonObject) -> object:
        return search_page_dict(
            self.client.related(
                args["paper_id"],
                **self._paging(args),
            )
        )

    def _versions(self, args: JsonObject) -> object:
        return search_page_dict(
            self.client.versions(
                args["cluster_id"],
                **self._paging(args),
            )
        )

    def _citation(self, args: JsonObject) -> object:
        return citation_bundle_dict(
            self.client.citation(
                args["paper_id"],
                position=args.get("position", 0),
            )
        )

    def _export(self, args: JsonObject) -> object:
        return citation_export_dict(
            self.client.export_citation(
                args["paper_id"],
                args["format"],
                position=args.get("position", 0),
            )
        )

    def _search_authors(self, args: JsonObject) -> object:
        return author_search_page_dict(
            self.client.search_authors(
                args["query"],
                next_token=args.get("next_token"),
            )
        )

    def _author_profile(self, args: JsonObject) -> object:
        values = {
            key: args[key]
            for key in ("start", "page_size", "sort")
            if key in args
        }
        return author_profile_dict(
            self.client.author_profile(args["author_id"], **values)
        )

    def _profile_article(self, args: JsonObject) -> object:
        return profile_article_dict(
            self.client.profile_article(
                args["author_id"],
                args["article_id"],
            )
        )


def _request(value: object) -> SearchRequest:
    if not isinstance(value, dict):
        raise ValueError("each batch request must be an object")
    converted = dict(value)
    for name in ("any_words", "exclude_words", "authors"):
        converted[name] = tuple(converted.get(name, ()))
    return SearchRequest(**converted)


def _schema(
    properties: JsonObject,
    *,
    required: tuple[str, ...] = (),
) -> JsonObject:
    schema: JsonObject = {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
    }
    if required:
        schema["required"] = list(required)
    return schema


def _strings() -> JsonObject:
    return {
        "type": "array",
        "items": {"type": "string"},
        "default": [],
    }
