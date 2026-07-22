"""Portable macOS server entry point used by the one-file distribution."""

from __future__ import annotations

from collections.abc import MutableMapping
import os
from pathlib import Path
import sys

from gemini_webapi.__main__ import main as cli_main
from gemini_webapi.cookie_sync import setup_chrome_sync
from gemini_webapi.errors import GeminiWebError


def distribution_directory() -> Path:
    """Return the folder containing the frozen executable."""

    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path.cwd().resolve()


def prepare_portable_runtime(
    directory: Path,
    environ: MutableMapping[str, str] | None = None,
) -> tuple[Path, Path, int]:
    """Pair the adjacent extension and configure owner-only runtime secrets."""

    environment = environ if environ is not None else os.environ
    root = directory.expanduser().resolve()
    extension_directory = root / "chrome-extension"
    secrets_directory = root / "secrets"
    token_path = secrets_directory / "chrome-sync-token.txt"
    cookie_path = secrets_directory / "gemini-cookie.txt"
    raw_port = environment.get("GEMINI_WEB_PORT", "8787")
    try:
        port = int(raw_port)
    except ValueError as exc:
        raise ValueError("GEMINI_WEB_PORT must be an integer") from exc

    setup_chrome_sync(
        extension_directory=extension_directory,
        token_path=token_path,
        port=port,
    )
    token = token_path.read_text(encoding="utf-8").strip()
    environment["GEMINI_WEB_COOKIE_FILE"] = str(cookie_path)
    environment["GEMINI_WEB_COOKIE_SYNC_TOKEN"] = token
    return extension_directory, cookie_path, port


def main() -> int:
    root = distribution_directory()
    try:
        extension_directory, cookie_path, port = prepare_portable_runtime(root)
    except (GeminiWebError, OSError, ValueError) as exc:
        print(f"Could not prepare Gemini Web API: {exc}", file=sys.stderr)
        return 1

    print("Gemini Web API portable server")
    print(f"Chrome extension: {extension_directory}")
    if not cookie_path.exists():
        print("Waiting for first Chrome sync. Load the extension, then refresh Gemini.")
    print(f"API: http://127.0.0.1:{port}")
    return cli_main(["serve"])


if __name__ == "__main__":
    raise SystemExit(main())
