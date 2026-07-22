from __future__ import annotations

import io
import json
import unittest

from scholar_webapi.client import ScholarClient
from scholar_webapi.config import Settings
from scholar_webapi.mcp_server import McpServer
from scholar_webapi.mcp_tools import ScholarTools
from test_client import FakeTransport


class McpServerTests(unittest.TestCase):
    def test_initialize_list_and_call_are_json_rpc_compliant(self) -> None:
        client = ScholarClient(
            Settings(),
            transport=FakeTransport(),  # type: ignore[arg-type]
        )
        requests = (
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "scholar_search",
                    "arguments": {"query": "research"},
                },
            },
        )
        stdin = io.StringIO(
            "".join(json.dumps(request) + "\n" for request in requests)
        )
        stdout = io.StringIO()
        McpServer(
            ScholarTools(client),
            stdin=stdin,
            stdout=stdout,
        ).run()
        responses = [
            json.loads(line) for line in stdout.getvalue().splitlines()
        ]
        self.assertEqual(
            responses[0]["result"]["serverInfo"]["name"],
            "google-scholar-unofficial",
        )
        self.assertEqual(len(responses[1]["result"]["tools"]), 11)
        self.assertFalse(responses[2]["result"]["isError"])
        self.assertEqual(
            responses[2]["result"]["structuredContent"]["object"],
            "scholar.search_page",
        )


if __name__ == "__main__":
    unittest.main()
