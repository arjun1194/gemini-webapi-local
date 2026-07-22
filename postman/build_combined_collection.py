"""Compose the independently maintained Gemini, News, and Scholar artifacts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIRECTORY = ROOT / "postman"
COLLECTION_OUTPUT = OUTPUT_DIRECTORY / "Google Unofficial APIs.postman_collection.json"
ENVIRONMENT_OUTPUT = OUTPUT_DIRECTORY / "Google Unofficial APIs Local.postman_environment.json"

SOURCES = (
    (
        "Gemini API (port 8787)",
        "Stateful chat, multimodal files, thinking, and Deep Research.",
        ROOT / "gemini" / "postman" / "Gemini Web API Local.postman_collection.json",
        ROOT / "gemini" / "postman" / "Gemini Web API Local.postman_environment.json",
    ),
    (
        "Google News API (port 8797)",
        "Public feeds, advanced search, full coverage, and publisher URL resolution.",
        ROOT / "news" / "postman" / "Google News Web API Local.postman_collection.json",
        ROOT / "news" / "postman" / "Google News Web API Local.postman_environment.json",
    ),
    (
        "Google Scholar API (port 8807)",
        "Research papers, citation graph traversal, public profiles, and citation exports.",
        ROOT / "scholar" / "postman" / "Google Scholar Web API Local.postman_collection.json",
        ROOT / "scholar" / "postman" / "Google Scholar Web API Local.postman_environment.json",
    ),
)


def build_collection() -> dict[str, Any]:
    source_collections = [_read_json(source[2]) for source in SOURCES]
    folders = []
    for source, collection in zip(SOURCES, source_collections, strict=True):
        folder: dict[str, Any] = {
            "name": source[0],
            "description": source[1],
            "auth": collection.get("auth", {"type": "noauth"}),
            "item": collection["item"],
        }
        if collection.get("event"):
            folder["event"] = collection["event"]
        folders.append(folder)

    variables: list[dict[str, Any]] = []
    for collection in source_collections:
        variables.extend(collection.get("variable", []))

    return {
        "info": {
            "_postman_id": "7e03ce38-ae88-4e9f-a392-f5eec9e58669",
            "name": "Google Unofficial APIs",
            "description": (
                "Unified localhost collection for the Gemini Web, Google News, "
                "and Google Scholar adapters. Start the services on ports 8787, "
                "8797, and 8807; import the "
                "companion environment, and run each folder independently. Postman "
                "never receives Google cookies, XSRF tokens, or browser-session data."
            ),
            "schema": (
                "https://schema.getpostman.com/json/collection/"
                "v2.1.0/collection.json"
            ),
        },
        "variable": variables,
        "item": folders,
    }


def build_environment() -> dict[str, Any]:
    values: list[dict[str, Any]] = []
    seen: set[str] = set()
    for source in SOURCES:
        environment = _read_json(source[3])
        for original in environment["values"]:
            item = dict(original)
            key = item["key"]
            if key in seen:
                raise ValueError(f"duplicate Postman environment key: {key}")
            seen.add(key)
            if key in {"local_api_key", "apiKey", "scholarApiKey"}:
                item["type"] = "secret"
            else:
                item.setdefault("type", "default")
            item.setdefault("enabled", True)
            values.append(item)
    return {
        "id": "6b3e4d8f-794a-48b4-8dd0-1586727233a4",
        "name": "Google Unofficial APIs Local",
        "values": values,
        "_postman_variable_scope": "environment",
        "_postman_exported_using": "Codex",
    }


def render(value: object) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def write_outputs() -> None:
    COLLECTION_OUTPUT.write_text(render(build_collection()), encoding="utf-8")
    ENVIRONMENT_OUTPUT.write_text(render(build_environment()), encoding="utf-8")


def check_outputs() -> bool:
    expected = {
        COLLECTION_OUTPUT: render(build_collection()),
        ENVIRONMENT_OUTPUT: render(build_environment()),
    }
    return all(path.is_file() and path.read_text(encoding="utf-8") == text for path, text in expected.items())


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Postman artifact must contain a JSON object: {path}")
    return value


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--check",
        action="store_true",
        help="Fail when generated files are missing or stale",
    )
    args = parser.parse_args()
    if args.check:
        return 0 if check_outputs() else 1
    write_outputs()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
