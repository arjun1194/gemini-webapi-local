"""Offline completeness and ownership checks for every maintained client."""

from __future__ import annotations

import json
from pathlib import Path
import re


CLIENTS_ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = Path(__file__).with_name("api-contract.json")

LANGUAGES = {
    "java": {
        "manifest": "pom.xml",
        "source": "src/main/java",
    },
    "kotlin": {
        "manifest": "build.gradle.kts",
        "source": "src/main/kotlin",
    },
    "swift": {
        "manifest": "Package.swift",
        "source": "Sources",
    },
    "typescript": {
        "manifest": "package.json",
        "source": "src",
    },
    "python": {
        "manifest": "pyproject.toml",
        "source": "src",
    },
}

LANGUAGE_NAMES = {
    "java": lambda name: name,
    "kotlin": lambda name: name,
    "swift": lambda name: name,
    "typescript": lambda name: name,
    "python": lambda name: re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower(),
}

FORBIDDEN_SDK_MARKERS = (
    "com.google.ai.client",
    "com.google.genai",
    "google.generativeai",
    "google.genai",
    "@google/generative-ai",
    "@google/genai",
    "openai.",
    "from openai",
)


def verify() -> None:
    contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
    if contract.get("contract_version") != "1.1.0":
        raise AssertionError("Unexpected or missing client contract version")
    operations = contract.get("operations")
    if not isinstance(operations, list) or len(operations) != 18:
        raise AssertionError("The owned contract must declare all 18 client operations")
    operation_names = [operation["name"] for operation in operations]
    if len(operation_names) != len(set(operation_names)):
        raise AssertionError("Client operation names must be unique")

    for language, settings in LANGUAGES.items():
        root = CLIENTS_ROOT / language
        manifest = root / settings["manifest"]
        if not manifest.is_file():
            raise AssertionError(f"{language} package manifest is missing: {manifest}")
        source_root = root / settings["source"]
        sources = [
            path
            for path in source_root.rglob("*")
            if path.suffix in {".java", ".kt", ".swift", ".ts", ".py"}
        ]
        if not sources:
            raise AssertionError(f"{language} client has no source files")
        source_text = "\n".join(path.read_text(encoding="utf-8") for path in sources)
        lowered = source_text.lower()
        for marker in FORBIDDEN_SDK_MARKERS:
            if marker in lowered:
                raise AssertionError(
                    f"{language} client imports a forbidden external SDK marker: {marker}"
                )
        for contract_name in operation_names:
            method_name = LANGUAGE_NAMES[language](contract_name)
            if re.search(rf"\b{re.escape(method_name)}\s*\(", source_text) is None:
                raise AssertionError(
                    f"{language} client is missing operation {method_name}"
                )


if __name__ == "__main__":
    verify()
    print("Verified 18 operations across 5 repository-owned clients.")
