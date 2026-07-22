"""OpenAPI description for the local HTTP delivery boundary."""

from __future__ import annotations

from .config import Settings


def openapi_document(settings: Settings) -> dict[str, object]:
    security = [{"bearerAuth": []}, {"apiKey": []}]
    feed_response = {
        "200": {
            "description": "Normalized Google News feed",
            "content": {
                "application/json": {
                    "schema": {"$ref": "#/components/schemas/NewsFeed"}
                }
            },
        },
        "400": {"$ref": "#/components/responses/InvalidRequest"},
        "502": {"$ref": "#/components/responses/UpstreamFailure"},
    }
    paths: dict[str, object] = {
        "/health": {
            "get": {
                "summary": "Local process health without probing Google",
                "responses": {"200": {"description": "Healthy"}},
            }
        },
        "/openapi.json": {
            "get": {
                "summary": "This OpenAPI document",
                "responses": {"200": {"description": "OpenAPI document"}},
            }
        },
        "/v1/capabilities": {
            "get": {
                "summary": "Discover supported public and intentionally unsupported account features",
                "security": security,
                "responses": {"200": {"description": "Capabilities"}},
            }
        },
        "/v1/editions": {
            "get": {
                "summary": "Read the active language, country, and edition",
                "security": security,
                "responses": {"200": {"description": "Active edition"}},
            }
        },
        "/v1/topics": {
            "get": {
                "summary": "List named topic identifiers",
                "security": security,
                "responses": {"200": {"description": "Topics"}},
            }
        },
        "/v1/top-stories": {
            "get": {
                "summary": "Fetch top stories",
                "security": security,
                "parameters": _page_parameters(),
                "responses": feed_response,
            }
        },
        "/v1/search": {
            "get": {
                "summary": "Search with keyword, date, source, site, and location filters",
                "security": security,
                "parameters": [
                    _query_parameter("q", required=True),
                    _query_parameter("when"),
                    _query_parameter("after"),
                    _query_parameter("before"),
                    _query_parameter("exact_phrase"),
                    _query_parameter("any", repeated=True),
                    _query_parameter("exclude", repeated=True),
                    _query_parameter("source", repeated=True),
                    _query_parameter("site", repeated=True),
                    _query_parameter("exclude_site", repeated=True),
                    _query_parameter("location"),
                    *_page_parameters(),
                ],
                "responses": feed_response,
            }
        },
        "/v1/search:batch": {
            "post": {
                "summary": "Run up to the configured maximum independent searches",
                "security": security,
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["requests"],
                                "properties": {
                                    "requests": {
                                        "type": "array",
                                        "items": {"$ref": "#/components/schemas/SearchRequest"},
                                    }
                                },
                            }
                        }
                    },
                },
                "responses": {"200": {"description": "Feed result list"}},
            }
        },
        "/v1/topics/{topic}": {
            "get": {
                "summary": "Fetch a named topic feed",
                "security": security,
                "parameters": [
                    _path_parameter("topic"),
                    *_page_parameters(),
                ],
                "responses": feed_response,
            }
        },
        "/v1/custom-topics/{topic_id}": {
            "get": {
                "summary": "Fetch an opaque Google News custom topic feed",
                "security": security,
                "parameters": [
                    _path_parameter("topic_id"),
                    *_page_parameters(),
                ],
                "responses": feed_response,
            }
        },
        "/v1/publications": {
            "get": {
                "summary": "Fetch a publisher by exact name or domain",
                "security": security,
                "parameters": [
                    _query_parameter("name"),
                    _query_parameter("domain"),
                    *_page_parameters(),
                ],
                "responses": feed_response,
            }
        },
        "/v1/publications/{publication_id}": {
            "get": {
                "summary": "Fetch an opaque Google News publication feed",
                "security": security,
                "parameters": [
                    _path_parameter("publication_id"),
                    *_page_parameters(),
                ],
                "responses": feed_response,
            }
        },
        "/v1/local": {
            "get": {
                "summary": "Search local news for a named place",
                "security": security,
                "parameters": [
                    _query_parameter("location", required=True),
                    _query_parameter("q"),
                    *_page_parameters(),
                ],
                "responses": feed_response,
            }
        },
        "/v1/stories/{story_id}": {
            "get": {
                "summary": "Fetch full-coverage articles and perspectives",
                "security": security,
                "parameters": [
                    _path_parameter("story_id"),
                    *_page_parameters(),
                ],
                "responses": feed_response,
            }
        },
        "/v1/articles/{article_id}/resolve": {
            "get": {
                "summary": "Resolve one Google News wrapper to its publisher URL",
                "security": security,
                "parameters": [_path_parameter("article_id")],
                "responses": {"200": {"description": "Publisher URL"}},
            }
        },
        "/v1/articles:resolve": {
            "post": {
                "summary": "Resolve a bounded list of Google News article IDs or URLs",
                "security": security,
                "requestBody": {
                    "required": True,
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "required": ["articles"],
                                "properties": {
                                    "articles": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                    }
                                },
                            }
                        }
                    },
                },
                "responses": {"200": {"description": "Resolution list"}},
            }
        },
    }
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Google News Web API Local",
            "version": "0.1.0",
            "description": (
                "Unofficial personal-use API over public Google News feeds. "
                "It does not use an account session or fetch publisher content."
            ),
        },
        "servers": [{"url": f"http://{settings.host}:{settings.port}"}],
        "paths": paths,
        "components": {
            "securitySchemes": {
                "bearerAuth": {"type": "http", "scheme": "bearer"},
                "apiKey": {"type": "apiKey", "in": "header", "name": "x-api-key"},
            },
            "responses": {
                "InvalidRequest": {"description": "Invalid request"},
                "UpstreamFailure": {"description": "Google News upstream failure"},
            },
            "schemas": {
                "SearchRequest": {
                    "type": "object",
                    "required": ["query"],
                    "properties": {
                        "query": {"type": "string"},
                        "when": {"type": ["string", "null"]},
                        "after": {"type": ["string", "null"], "format": "date"},
                        "before": {"type": ["string", "null"], "format": "date"},
                        "sources": {"type": "array", "items": {"type": "string"}},
                        "sites": {"type": "array", "items": {"type": "string"}},
                        "location": {"type": ["string", "null"]},
                        "limit": {"type": "integer", "minimum": 1, "maximum": 100},
                        "offset": {"type": "integer", "minimum": 0, "maximum": 99},
                        "resolve_urls": {"type": "boolean"},
                    },
                },
                "NewsFeed": {
                    "type": "object",
                    "required": ["object", "kind", "data", "pagination"],
                    "properties": {
                        "object": {"const": "news.feed"},
                        "kind": {"type": "string"},
                        "title": {"type": "string"},
                        "google_url": {"type": "string", "format": "uri"},
                        "cached": {"type": "boolean"},
                        "data": {
                            "type": "array",
                            "items": {"$ref": "#/components/schemas/NewsArticle"},
                        },
                        "pagination": {"type": "object"},
                    },
                },
                "NewsArticle": {
                    "type": "object",
                    "required": ["id", "title", "google_url", "related"],
                    "properties": {
                        "id": {"type": "string"},
                        "title": {"type": "string"},
                        "google_url": {"type": "string", "format": "uri"},
                        "resolved_url": {"type": ["string", "null"], "format": "uri"},
                        "published_at": {"type": ["string", "null"], "format": "date-time"},
                        "publisher": {"type": ["object", "null"]},
                        "story_id": {"type": ["string", "null"]},
                        "related": {"type": "array", "items": {"type": "object"}},
                    },
                },
            },
        },
    }


def _page_parameters() -> list[dict[str, object]]:
    return [
        {
            "name": "limit",
            "in": "query",
            "schema": {"type": "integer", "minimum": 1, "maximum": 100, "default": 100},
        },
        {
            "name": "offset",
            "in": "query",
            "schema": {"type": "integer", "minimum": 0, "maximum": 99, "default": 0},
        },
        {
            "name": "sort",
            "in": "query",
            "schema": {"type": "string", "enum": ["feed", "published_at"]},
        },
        {
            "name": "resolve_urls",
            "in": "query",
            "schema": {"type": "boolean", "default": False},
        },
    ]


def _query_parameter(
    name: str,
    *,
    required: bool = False,
    repeated: bool = False,
) -> dict[str, object]:
    schema: dict[str, object] = {"type": "string"}
    if repeated:
        schema = {"type": "array", "items": {"type": "string"}}
    return {
        "name": name,
        "in": "query",
        "required": required,
        "explode": repeated,
        "schema": schema,
    }


def _path_parameter(name: str) -> dict[str, object]:
    return {
        "name": name,
        "in": "path",
        "required": True,
        "schema": {"type": "string"},
    }
