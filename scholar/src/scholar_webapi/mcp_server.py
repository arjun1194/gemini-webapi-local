"""Dependency-free MCP stdio delivery adapter for Google Scholar."""

from __future__ import annotations

import json
import sys
from typing import Any, TextIO

from .composition import build_client
from .errors import ScholarWebError
from .mcp_tools import JsonObject, ScholarTools


SERVER_NAME = "google-scholar-unofficial"
SERVER_VERSION = "0.1.0"
PROTOCOL_VERSION = "2025-06-18"
INSTRUCTIONS = (
    "Use these read-only tools for low-volume public Google Scholar research. "
    "Search before following citation, related-paper, version, export, or profile "
    "links. Results are metadata and access links, not downloaded paper content. "
    "Never claim My Library, alert, private-profile, CAPTCHA-bypass, or bulk access."
)


class McpServer:
    def __init__(
        self,
        tools: ScholarTools,
        *,
        stdin: TextIO,
        stdout: TextIO,
    ) -> None:
        self.tools = tools
        self.stdin = stdin
        self.stdout = stdout

    def run(self) -> None:
        for line in self.stdin:
            if not line.strip():
                continue
            response = self._handle_line(line)
            if response is not None:
                self.stdout.write(
                    json.dumps(response, separators=(",", ":")) + "\n"
                )
                self.stdout.flush()

    def _handle_line(self, line: str) -> JsonObject | None:
        request_id: Any = None
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                raise RpcError(-32600, "request must be an object")
            request_id = request.get("id")
            method = request.get("method")
            params = request.get("params", {})
            if request_id is None:
                return None
            result = self._dispatch(method, params)
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": result,
            }
        except json.JSONDecodeError:
            return _error(None, -32700, "invalid JSON")
        except RpcError as exc:
            return _error(request_id, exc.code, str(exc))
        except (ScholarWebError, ValueError, TypeError, KeyError) as exc:
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{"type": "text", "text": str(exc)}],
                    "isError": True,
                },
            }
        except Exception:
            return _error(request_id, -32603, "internal server error")

    def _dispatch(self, method: object, params: object) -> JsonObject:
        if not isinstance(params, dict):
            raise RpcError(-32602, "params must be an object")
        if method == "initialize":
            return {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {
                    "name": SERVER_NAME,
                    "version": SERVER_VERSION,
                },
                "instructions": INSTRUCTIONS,
            }
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": self.tools.definitions()}
        if method == "tools/call":
            name = params.get("name")
            arguments = params.get("arguments", {})
            if not isinstance(name, str) or not isinstance(arguments, dict):
                raise RpcError(
                    -32602,
                    "tools/call requires a name and object arguments",
                )
            value = self.tools.call(name, arguments)
            rendered = json.dumps(
                value,
                ensure_ascii=False,
                separators=(",", ":"),
            )
            return {
                "content": [{"type": "text", "text": rendered}],
                "structuredContent": value,
                "isError": False,
            }
        raise RpcError(-32601, f"method not found: {method}")


class RpcError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def _error(
    request_id: Any,
    code: int,
    message: str,
) -> JsonObject:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }


def main() -> None:
    server = McpServer(
        ScholarTools(build_client()),
        stdin=sys.stdin,
        stdout=sys.stdout,
    )
    server.run()


if __name__ == "__main__":
    main()
