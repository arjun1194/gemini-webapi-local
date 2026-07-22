"""Command-line entry point."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from .client import GeminiClient
from .config import Settings
from .cookie_sync import setup_chrome_sync
from .diagnostics import redacted_stream_report
from .errors import GeminiWebError
from .models import DEFAULT_MODEL, resolve_model
from .onboarding import DEFAULT_COOKIE_PATH, import_cookie_from_clipboard
from .server import serve
from .transport import GeminiWebTransport


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="gemini-webapi",
        description="Unofficial personal-use adapter for Gemini Web",
    )
    subparsers = parser.add_subparsers(dest="command")
    serve_parser = subparsers.add_parser("serve", help="Start the localhost HTTP API")
    serve_parser.add_argument(
        "--parent-pid",
        type=int,
        help="Exit automatically when this owning process exits",
    )
    subparsers.add_parser("doctor", help="Validate cookies and bootstrap without prompting Gemini")
    subparsers.add_parser(
        "diagnose-bootstrap",
        help="Print only redacted facts about the Gemini session bootstrap page",
    )
    subparsers.add_parser(
        "diagnose-protocol",
        help="Send one fixed prompt and print only redacted response structure",
    )
    setup_parser = subparsers.add_parser(
        "setup-cookie",
        help="Import a Cookie header you explicitly copied to the macOS clipboard",
    )
    setup_parser.add_argument("--clipboard", action="store_true", required=True)
    setup_parser.add_argument("--replace", action="store_true")
    setup_parser.add_argument("--path", type=Path, default=DEFAULT_COOKIE_PATH)
    chrome_sync_parser = subparsers.add_parser(
        "setup-chrome-sync",
        help="Pair the local API with the narrowly scoped Chrome companion",
    )
    chrome_sync_parser.add_argument("--replace", action="store_true")
    chrome_sync_parser.add_argument("--port", type=int, default=8787)
    prompt_parser = subparsers.add_parser("prompt", help="Send one text prompt")
    prompt_parser.add_argument("text")
    prompt_parser.add_argument("--model", default=DEFAULT_MODEL)
    prompt_parser.add_argument("--stream", action="store_true")
    args = parser.parse_args(argv)
    command = args.command or "serve"

    try:
        if command == "setup-cookie":
            destination = import_cookie_from_clipboard(args.path, replace=args.replace)
            print(f"Cookie saved securely to {destination}")
            print("The cookie value was validated but was not displayed.")
            return 0
        if command == "setup-chrome-sync":
            setup = setup_chrome_sync(replace=args.replace, port=args.port)
            action = "created" if setup.created_token else "reused"
            print(f"Chrome cookie sync pairing {action}.")
            print(f"Load this folder once in Chrome: {setup.extension_directory}")
            print("No cookie or pairing token was displayed.")
            return 0
        settings = Settings.from_env()
        if command == "serve":
            parent_pid = getattr(args, "parent_pid", None)
            if parent_pid is not None and parent_pid <= 0:
                parser.error("--parent-pid must be a positive process ID")
            serve(settings, parent_pid=parent_pid)
            return 0
        if command == "doctor":
            metadata = GeminiWebTransport(settings).bootstrap(force=True)
            print(
                json.dumps(
                    {
                        "ok": True,
                        "build_label": metadata.build_label,
                        "xsrf_token_found": bool(metadata.xsrf_token),
                        "cookie_file_private": settings.cookie_file_is_private(),
                        "auth_user": settings.auth_user,
                    },
                    indent=2,
                )
            )
            return 0
        if command == "diagnose-bootstrap":
            report = GeminiWebTransport(settings).bootstrap_diagnostics()
            print(json.dumps(report, indent=2))
            return 0
        if command == "diagnose-protocol":
            spec, thinking_level = resolve_model(DEFAULT_MODEL)
            transport = GeminiWebTransport(settings)
            lines = transport.stream_generate(
                "Diagnostic request: reply only OK.",
                mode=spec.mode,
                thinking_level=thinking_level,
            )
            print(json.dumps(redacted_stream_report(lines), indent=2))
            return 0
        client = GeminiClient(settings)
        if args.stream:
            for event in client.stream(args.text, model=args.model):
                if event.delta:
                    print(event.delta, end="", flush=True)
            print()
        else:
            print(client.generate(args.text, model=args.model).text)
        return 0
    except GeminiWebError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
