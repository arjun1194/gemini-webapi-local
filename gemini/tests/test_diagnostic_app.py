from __future__ import annotations

from http.client import HTTPConnection
import json
from pathlib import Path
import threading
import unittest

from gemini_webapi.config import Settings
from gemini_webapi.diagnostic_app import load_diagnostic_asset
from gemini_webapi.server import GeminiAPIServer


GEMINI_ROOT = Path(__file__).resolve().parents[1]
CONTRACT_PATH = GEMINI_ROOT / "clients" / "contract" / "api-contract.json"


class DiagnosticAssetTests(unittest.TestCase):
    def test_known_assets_load_and_unknown_paths_are_rejected(self) -> None:
        page = load_diagnostic_asset("/test-app/")
        script = load_diagnostic_asset("/test-app/diagnostic-suite.js")

        self.assertIsNotNone(page)
        self.assertIsNotNone(script)
        assert page is not None
        assert script is not None
        self.assertEqual(page.content_type, "text/html; charset=utf-8")
        self.assertIn(b"API diagnostics", page.content)
        self.assertIn(b"class DiagnosticSuite", script.content)
        self.assertIsNone(load_diagnostic_asset("/test-app/../config.py"))
        self.assertIsNone(load_diagnostic_asset("/test-app/missing.js"))

    def test_dashboard_covers_the_owned_public_contract(self) -> None:
        contract = json.loads(CONTRACT_PATH.read_text(encoding="utf-8"))
        config = load_diagnostic_asset("/test-app/config.js")
        assert config is not None
        source = config.content.decode("utf-8")

        for operation in contract["operations"]:
            with self.subTest(operation=operation["name"]):
                self.assertIn(f'id: "{operation["name"]}"', source)
        self.assertIn('id: "updateConversation"', source)


class DiagnosticHTTPTests(unittest.TestCase):
    def setUp(self) -> None:
        settings = Settings(
            cookie_header="SID=fake",
            host="127.0.0.1",
            port=0,
            local_api_key="local-test-key",
        )
        self.server = GeminiAPIServer(settings, client=object())  # type: ignore[arg-type]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.port = self.server.server_address[1]

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def request(self, path: str):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=2)
        connection.request("GET", path)
        response = connection.getresponse()
        body = response.read()
        headers = dict(response.getheaders())
        connection.close()
        return response.status, headers, body

    def test_dashboard_is_served_without_exposing_the_api_key(self) -> None:
        status, headers, body = self.request("/test-app/")

        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/html; charset=utf-8")
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertIn(b"Kept only in this page", body)
        self.assertNotIn(b"local-test-key", body)

    def test_short_paths_redirect_to_the_canonical_dashboard_url(self) -> None:
        for path in ("/test", "/test-app"):
            with self.subTest(path=path):
                status, headers, body = self.request(path)
                self.assertEqual(status, 302)
                self.assertEqual(headers["Location"], "/test-app/")
                self.assertEqual(body, b"")

    def test_javascript_assets_have_safe_content_headers(self) -> None:
        status, headers, body = self.request("/test-app/app.js")

        self.assertEqual(status, 200)
        self.assertEqual(headers["Content-Type"], "text/javascript; charset=utf-8")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertIn(b"runDiagnostics", body)


if __name__ == "__main__":
    unittest.main()
