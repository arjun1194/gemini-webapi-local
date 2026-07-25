"""Serve the dependency-free browser diagnostic bundled with the local API."""

from __future__ import annotations

from dataclasses import dataclass
from importlib.resources import files


TEST_APP_ROOT = "/test-app/"


@dataclass(frozen=True, slots=True)
class DiagnosticAsset:
    content: bytes
    content_type: str


_ASSETS = {
    TEST_APP_ROOT: ("index.html", "text/html; charset=utf-8"),
    f"{TEST_APP_ROOT}styles.css": ("styles.css", "text/css; charset=utf-8"),
    f"{TEST_APP_ROOT}config.js": ("config.js", "text/javascript; charset=utf-8"),
    f"{TEST_APP_ROOT}api-client.js": (
        "api-client.js",
        "text/javascript; charset=utf-8",
    ),
    f"{TEST_APP_ROOT}diagnostic-suite.js": (
        "diagnostic-suite.js",
        "text/javascript; charset=utf-8",
    ),
    f"{TEST_APP_ROOT}app.js": ("app.js", "text/javascript; charset=utf-8"),
}


def load_diagnostic_asset(path: str) -> DiagnosticAsset | None:
    """Return only a known test-app asset; arbitrary filesystem paths are rejected."""

    asset = _ASSETS.get(path)
    if asset is None:
        return None
    filename, content_type = asset
    content = (
        files("gemini_webapi")
        .joinpath("diagnostic_app", filename)
        .read_bytes()
    )
    return DiagnosticAsset(content=content, content_type=content_type)
