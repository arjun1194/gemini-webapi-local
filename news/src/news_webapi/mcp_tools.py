"""MCP tool definitions and dispatch over the stable NewsClient boundary."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .client import NewsClient
from .models import SearchRequest
from .serialization import feed_page_dict, resolution_dict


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


class NewsTools:
    """Owned MCP use-case adapter; transport and wire protocols remain elsewhere."""

    def __init__(self, client: NewsClient) -> None:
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
            "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 20},
            "offset": {"type": "integer", "minimum": 0, "maximum": 99, "default": 0},
            "sort": {"type": "string", "enum": ["feed", "published_at"], "default": "feed"},
            "resolve_urls": {"type": "boolean", "default": False},
        }
        return (
            Tool("news_top_stories", "Google News top stories", "Get current top stories for the configured Google News edition.", _schema(paging), self._top),
            Tool("news_search", "Search Google News", "Search public Google News with source, site, location, phrase, exclusion, and date filters.", _schema({"query": {"type": "string", "minLength": 1}, "exact_phrase": {"type": "string"}, "any_terms": _strings(), "exclude_terms": _strings(), "sources": _strings(), "sites": _strings(), "exclude_sites": _strings(), "location": {"type": "string"}, "when": {"type": "string", "description": "Relative range such as 24h or 7d."}, "after": {"type": "string", "format": "date"}, "before": {"type": "string", "format": "date"}, **paging}, required=("query",)), self._search),
            Tool("news_topic", "Google News topic", "Get a named topic feed: WORLD, NATION, BUSINESS, TECHNOLOGY, ENTERTAINMENT, SPORTS, SCIENCE, or HEALTH.", _schema({"topic": {"type": "string", "enum": ["WORLD", "NATION", "BUSINESS", "TECHNOLOGY", "ENTERTAINMENT", "SPORTS", "SCIENCE", "HEALTH"]}, **paging}, required=("topic",)), self._topic),
            Tool("news_custom_topic", "Google News custom topic", "Get a public custom-topic feed by an opaque ID copied from a Google News URL.", _schema({"topic_id": _opaque_id(), **paging}, required=("topic_id",)), self._custom_topic),
            Tool("news_publication", "Google News publication", "Get stories from a publication by source name or domain.", _schema({"identifier": {"type": "string", "minLength": 1}, "by": {"type": "string", "enum": ["auto", "name", "domain"], "default": "auto"}, **paging}, required=("identifier",)), self._publication),
            Tool("news_publication_by_id", "Google News publication ID", "Get a publication feed by an opaque Google News publication ID.", _schema({"publication_id": _opaque_id(), **paging}, required=("publication_id",)), self._publication_by_id),
            Tool("news_local", "Google local news", "Get local news for a city, region, or other location, optionally narrowed by a query.", _schema({"location": {"type": "string", "minLength": 1}, "query": {"type": "string"}, **paging}, required=("location",)), self._local),
            Tool("news_full_coverage", "Google News full coverage", "Get the full-coverage cluster and perspectives for an opaque story ID.", _schema({"story_id": _opaque_id(), **paging}, required=("story_id",)), self._full_coverage),
            Tool("news_resolve_article", "Resolve Google News article URL", "Resolve one Google News wrapper URL or article ID to its publisher URL without downloading publisher content.", _schema({"article": {"type": "string", "minLength": 8}}, required=("article",)), self._resolve),
            Tool("news_batch_search", "Batch search Google News", "Run up to the configured batch limit of independent Google News searches.", _schema({"requests": {"type": "array", "minItems": 1, "items": {"type": "object"}}}, required=("requests",)), self._batch_search),
            Tool("news_resolve_articles", "Resolve Google News article URLs", "Resolve a bounded list of Google News wrapper URLs or article IDs.", _schema({"articles": {"type": "array", "minItems": 1, "items": {"type": "string", "minLength": 8}}}, required=("articles",)), self._resolve_many),
        )

    def _paging(self, args: JsonObject) -> JsonObject:
        return {key: args[key] for key in ("limit", "offset", "sort", "resolve_urls") if key in args}

    def _top(self, args: JsonObject) -> object:
        return feed_page_dict(self.client.top_stories(**self._paging(args)))

    def _search(self, args: JsonObject) -> object:
        values = dict(args)
        query = values.pop("query")
        return feed_page_dict(self.client.search(query, **values))

    def _topic(self, args: JsonObject) -> object:
        return feed_page_dict(self.client.topic(args["topic"], **self._paging(args)))

    def _custom_topic(self, args: JsonObject) -> object:
        return feed_page_dict(self.client.custom_topic(args["topic_id"], **self._paging(args)))

    def _publication(self, args: JsonObject) -> object:
        values = self._paging(args)
        if "by" in args:
            values["by"] = args["by"]
        return feed_page_dict(self.client.publication(args["identifier"], **values))

    def _publication_by_id(self, args: JsonObject) -> object:
        return feed_page_dict(self.client.publication_by_id(args["publication_id"], **self._paging(args)))

    def _local(self, args: JsonObject) -> object:
        values = self._paging(args)
        if "query" in args:
            values["query"] = args["query"]
        return feed_page_dict(self.client.local(args["location"], **values))

    def _full_coverage(self, args: JsonObject) -> object:
        return feed_page_dict(self.client.full_coverage(args["story_id"], **self._paging(args)))

    def _resolve(self, args: JsonObject) -> object:
        return resolution_dict(self.client.resolve_article(args["article"]))

    def _batch_search(self, args: JsonObject) -> object:
        requests = tuple(SearchRequest(**value) for value in args["requests"])
        return {"data": [feed_page_dict(page) for page in self.client.batch_search(requests)]}

    def _resolve_many(self, args: JsonObject) -> object:
        return {"data": [resolution_dict(value) for value in self.client.resolve_articles(args["articles"])]}


def _schema(properties: JsonObject, *, required: tuple[str, ...] = ()) -> JsonObject:
    schema: JsonObject = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    return schema


def _strings() -> JsonObject:
    return {"type": "array", "items": {"type": "string"}, "default": []}


def _opaque_id() -> JsonObject:
    return {"type": "string", "minLength": 8, "maxLength": 2048, "pattern": "^[A-Za-z0-9_-]+$"}
