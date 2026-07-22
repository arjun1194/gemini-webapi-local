from __future__ import annotations

import io
import json
import unittest

from news_webapi.mcp_server import McpServer, PROTOCOL_VERSION


class _FakeTools:
    def definitions(self):
        return [{"name": "news_test", "inputSchema": {"type": "object"}}]

    def call(self, name, arguments):
        if name != "news_test":
            raise ValueError("unknown tool")
        return {"echo": arguments}


class McpServerTests(unittest.TestCase):
    def request(self, payload):
        stdout = io.StringIO()
        server = McpServer(_FakeTools(), stdin=io.StringIO(), stdout=stdout)  # type: ignore[arg-type]
        return server._handle_line(json.dumps(payload))

    def test_initialize_advertises_tools(self):
        response = self.request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
        self.assertEqual(response["result"]["protocolVersion"], PROTOCOL_VERSION)
        self.assertIn("tools", response["result"]["capabilities"])

    def test_list_and_call_tools(self):
        listed = self.request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        self.assertEqual(listed["result"]["tools"][0]["name"], "news_test")
        called = self.request({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "news_test", "arguments": {"q": "AI"}}})
        self.assertEqual(called["result"]["structuredContent"], {"echo": {"q": "AI"}})

    def test_tool_error_is_a_tool_result(self):
        response = self.request({"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "missing", "arguments": {}}})
        self.assertTrue(response["result"]["isError"])

    def test_notification_has_no_response(self):
        self.assertIsNone(self.request({"jsonrpc": "2.0", "method": "notifications/initialized"}))


if __name__ == "__main__":
    unittest.main()
