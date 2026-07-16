"""Explicit, secret-safe cookie handoff from the user's clipboard."""

from __future__ import annotations

import os
from pathlib import Path
import subprocess

from .config import parse_cookie_text
from .errors import ConfigurationError


MAX_CLIPBOARD_BYTES = 262_144
DEFAULT_COOKIE_PATH = Path("secrets/gemini-cookie.txt")


def import_cookie_from_clipboard(
    destination: Path = DEFAULT_COOKIE_PATH,
    *,
    replace: bool = False,
) -> Path:
    """Read a user-copied Cookie header and persist only its normalized value."""

    try:
        result = subprocess.run(
            ["pbpaste"],
            check=True,
            capture_output=True,
            timeout=5,
        )
    except FileNotFoundError as exc:
        raise ConfigurationError("Clipboard import currently requires macOS pbpaste") from exc
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise ConfigurationError("Could not read the macOS clipboard") from exc
    if len(result.stdout) > MAX_CLIPBOARD_BYTES:
        raise ConfigurationError("Clipboard content is too large to be a Cookie header")
    try:
        text = result.stdout.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ConfigurationError("Clipboard content is not UTF-8 text") from exc
    return save_cookie_text(text, destination, replace=replace)


def save_cookie_text(text: str, destination: Path, *, replace: bool = False) -> Path:
    """Validate, normalize, and write a cookie file with mode 0600."""

    material = parse_cookie_text(text)
    destination = destination.expanduser().resolve()
    destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    destination.parent.chmod(0o700)

    flags = os.O_WRONLY | os.O_CREAT
    flags |= os.O_TRUNC if replace else os.O_EXCL
    try:
        descriptor = os.open(destination, flags, 0o600)
    except FileExistsError as exc:
        raise ConfigurationError(
            f"Cookie file already exists: {destination}. Use --replace to overwrite it."
        ) from exc
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(material.header)
            stream.write("\n")
    except Exception:
        try:
            destination.unlink(missing_ok=True)
        finally:
            raise
    return destination

