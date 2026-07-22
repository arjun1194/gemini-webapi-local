"""OpenAPI document for the localhost Scholar delivery boundary."""

from __future__ import annotations

from .config import Settings


def openapi_document(settings: Settings) -> dict[str, object]:
    security: list[dict[str, list[str]]] = (
        [{"bearerAuth": []}, {"apiKey": []}]
        if settings.local_api_key
        else []
    )
    search_parameters = [
        _query("q", required=True),
        _query("exact_phrase"),
        _query("any", repeated=True),
        _query("exclude", repeated=True),
        _query("author", repeated=True),
        _query("publication"),
        _query("year_from", schema={"type": "integer"}),
        _query("year_to", schema={"type": "integer"}),
        _query(
            "scope",
            schema={
                "type": "string",
                "enum": ["anywhere", "title"],
                "default": "anywhere",
            },
        ),
        _query(
            "sort",
            schema={
                "type": "string",
                "enum": ["relevance", "date"],
                "default": "relevance",
            },
        ),
        _query(
            "include_patents",
            schema={"type": "boolean", "default": True},
        ),
        _query(
            "include_citations",
            schema={"type": "boolean", "default": True},
        ),
        *_page_parameters(),
    ]
    search_response = {
        "200": {
            "description": "A bounded Google Scholar result page",
            "content": {
                "application/json": {
                    "schema": {
                        "$ref": "#/components/schemas/SearchPage"
                    }
                }
            },
        },
        "400": {"$ref": "#/components/responses/InvalidRequest"},
        "429": {"$ref": "#/components/responses/RateLimited"},
        "503": {"$ref": "#/components/responses/HumanVerification"},
    }
    paths: dict[str, object] = {
        "/health": {
            "get": {
                "summary": "Local health without an upstream request",
                "responses": {"200": {"description": "Healthy"}},
            }
        },
        "/openapi.json": {
            "get": {
                "summary": "OpenAPI 3.1 document",
                "responses": {"200": {"description": "OpenAPI document"}},
            }
        },
        "/v1/capabilities": {
            "get": {
                "summary": "Discover supported and deliberately unsupported features",
                "security": security,
                "responses": {"200": {"description": "Capabilities"}},
            }
        },
        "/v1/search": {
            "get": {
                "summary": "Search research papers with Scholar advanced filters",
                "security": security,
                "parameters": search_parameters,
                "responses": search_response,
            }
        },
        "/v1/search:batch": {
            "post": {
                "summary": "Run a small bounded list of independent searches",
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
                                        "minItems": 1,
                                        "maxItems": settings.max_batch_size,
                                        "items": {
                                            "$ref": "#/components/schemas/SearchRequest"
                                        },
                                    }
                                },
                                "additionalProperties": False,
                            }
                        }
                    },
                },
                "responses": {"200": {"description": "Search page list"}},
            }
        },
        "/v1/papers/{paper_id}": {
            "get": {
                "summary": "Look up one paper by its Scholar result ID",
                "security": security,
                "parameters": [_path("paper_id")],
                "responses": {"200": {"description": "Paper"}},
            }
        },
        "/v1/papers/{cluster_id}/citations": {
            "get": {
                "summary": "Find papers that cite a Scholar cluster",
                "security": security,
                "parameters": [
                    _path("cluster_id", pattern="^[0-9]+$"),
                    *_page_parameters(),
                ],
                "responses": search_response,
            }
        },
        "/v1/papers/{paper_id}/related": {
            "get": {
                "summary": "Find papers related to a Scholar result",
                "security": security,
                "parameters": [
                    _path("paper_id"),
                    *_page_parameters(),
                ],
                "responses": search_response,
            }
        },
        "/v1/papers/{cluster_id}/versions": {
            "get": {
                "summary": "List versions in a Scholar paper cluster",
                "security": security,
                "parameters": [
                    _path("cluster_id", pattern="^[0-9]+$"),
                    *_page_parameters(),
                ],
                "responses": search_response,
            }
        },
        "/v1/papers/{paper_id}/citation": {
            "get": {
                "summary": "Get formatted citations and signed export links",
                "security": security,
                "parameters": [
                    _path("paper_id"),
                    _query(
                        "position",
                        schema={
                            "type": "integer",
                            "minimum": 0,
                            "maximum": 19,
                            "default": 0,
                        },
                    ),
                ],
                "responses": {"200": {"description": "Citation bundle"}},
            }
        },
        "/v1/papers/{paper_id}/citation/export": {
            "get": {
                "summary": "Download one signed Scholar citation export",
                "security": security,
                "parameters": [
                    _path("paper_id"),
                    _query(
                        "format",
                        required=True,
                        schema={
                            "type": "string",
                            "enum": [
                                "bibtex",
                                "endnote",
                                "refman",
                                "refworks",
                            ],
                        },
                    ),
                    _query(
                        "position",
                        schema={
                            "type": "integer",
                            "minimum": 0,
                            "maximum": 19,
                            "default": 0,
                        },
                    ),
                ],
                "responses": {"200": {"description": "Citation export"}},
            }
        },
        "/v1/authors:search": {
            "get": {
                "summary": "Search public Scholar profiles; may require Google sign-in",
                "security": security,
                "parameters": [
                    _query("q", required=True),
                    _query("next_token"),
                ],
                "responses": {
                    "200": {"description": "Author search page"},
                    "401": {
                        "description": "Scholar redirected this surface to sign-in"
                    },
                },
            }
        },
        "/v1/authors/{author_id}": {
            "get": {
                "summary": "Get a public profile, metrics, and publications",
                "security": security,
                "parameters": [
                    _path("author_id"),
                    _query(
                        "start",
                        schema={
                            "type": "integer",
                            "minimum": 0,
                            "default": 0,
                        },
                    ),
                    _query(
                        "page_size",
                        schema={
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 100,
                            "default": 20,
                        },
                    ),
                    _query(
                        "sort",
                        schema={
                            "type": "string",
                            "enum": ["citations", "year", "title"],
                            "default": "citations",
                        },
                    ),
                ],
                "responses": {"200": {"description": "Public author profile"}},
            }
        },
        "/v1/authors/{author_id}/articles/{article_id}": {
            "get": {
                "summary": "Get full bibliographic detail for a profile publication",
                "security": security,
                "parameters": [
                    _path("author_id"),
                    _path("article_id"),
                ],
                "responses": {"200": {"description": "Profile publication"}},
            }
        },
    }
    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Google Scholar Web API Local",
            "version": "0.1.0",
            "description": (
                "Unofficial personal-use API over public Google Scholar pages. "
                "It is read-only, low-volume, does not use account cookies, "
                "does not fetch papers, and never bypasses human verification."
            ),
        },
        "servers": [
            {"url": f"http://{settings.host}:{settings.port}"}
        ],
        "paths": paths,
        "components": {
            "securitySchemes": {
                "bearerAuth": {
                    "type": "http",
                    "scheme": "bearer",
                },
                "apiKey": {
                    "type": "apiKey",
                    "in": "header",
                    "name": "x-api-key",
                },
            },
            "responses": {
                "InvalidRequest": {"description": "Invalid request"},
                "RateLimited": {"description": "Scholar rate limit reached"},
                "HumanVerification": {
                    "description": "Manual human verification is required"
                },
            },
            "schemas": {
                "SearchRequest": {
                    "type": "object",
                    "required": ["query"],
                    "properties": {
                        "query": {"type": "string"},
                        "exact_phrase": {"type": ["string", "null"]},
                        "any_words": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "exclude_words": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "authors": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "publication": {"type": ["string", "null"]},
                        "year_from": {"type": ["integer", "null"]},
                        "year_to": {"type": ["integer", "null"]},
                        "scope": {
                            "type": "string",
                            "enum": ["anywhere", "title"],
                        },
                        "sort": {
                            "type": "string",
                            "enum": ["relevance", "date"],
                        },
                        "include_patents": {"type": "boolean"},
                        "include_citations": {"type": "boolean"},
                        "start": {"type": "integer", "minimum": 0},
                        "page_size": {
                            "type": "integer",
                            "minimum": 1,
                            "maximum": 20,
                        },
                    },
                    "additionalProperties": False,
                },
                "SearchPage": {
                    "type": "object",
                    "required": [
                        "object",
                        "query",
                        "google_url",
                        "data",
                        "pagination",
                    ],
                    "properties": {
                        "object": {"const": "scholar.search_page"},
                        "query": {"type": "string"},
                        "google_url": {
                            "type": "string",
                            "format": "uri",
                        },
                        "cached": {"type": "boolean"},
                        "data": {
                            "type": "array",
                            "items": {
                                "$ref": "#/components/schemas/Paper"
                            },
                        },
                        "pagination": {"type": "object"},
                    },
                },
                "Paper": {
                    "type": "object",
                    "required": [
                        "id",
                        "kind",
                        "title",
                        "google_url",
                        "authors",
                        "access_links",
                    ],
                    "properties": {
                        "id": {"type": "string"},
                        "kind": {
                            "type": "string",
                            "enum": ["article", "citation"],
                        },
                        "title": {"type": "string"},
                        "result_url": {
                            "type": ["string", "null"],
                            "format": "uri",
                        },
                        "google_url": {
                            "type": "string",
                            "format": "uri",
                        },
                        "cluster_id": {
                            "type": ["string", "null"]
                        },
                        "cited_by_count": {
                            "type": ["integer", "null"]
                        },
                        "authors": {"type": "array"},
                        "access_links": {"type": "array"},
                    },
                },
            },
        },
    }


def _page_parameters() -> list[dict[str, object]]:
    return [
        _query(
            "start",
            schema={
                "type": "integer",
                "minimum": 0,
                "maximum": 990,
                "default": 0,
            },
        ),
        _query(
            "page_size",
            schema={
                "type": "integer",
                "minimum": 1,
                "maximum": 20,
                "default": 10,
            },
        ),
    ]


def _query(
    name: str,
    *,
    required: bool = False,
    repeated: bool = False,
    schema: dict[str, object] | None = None,
) -> dict[str, object]:
    value_schema = schema or {"type": "string"}
    if repeated:
        value_schema = {
            "type": "array",
            "items": value_schema,
        }
    return {
        "name": name,
        "in": "query",
        "required": required,
        "explode": repeated,
        "schema": value_schema,
    }


def _path(
    name: str,
    *,
    pattern: str = "^[A-Za-z0-9_:-]+$",
) -> dict[str, object]:
    return {
        "name": name,
        "in": "path",
        "required": True,
        "schema": {
            "type": "string",
            "pattern": pattern,
        },
    }
