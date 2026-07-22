from __future__ import annotations

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
EXTENSION = ROOT / "chrome-extension"


class ChromeExtensionTests(unittest.TestCase):
    def test_manifest_has_narrow_permissions(self) -> None:
        manifest = json.loads((EXTENSION / "manifest.json").read_text())
        self.assertEqual(manifest["manifest_version"], 3)
        self.assertEqual(set(manifest["permissions"]), {"storage", "webRequest"})
        self.assertEqual(
            set(manifest["host_permissions"]),
            {"https://gemini.google.com/*", "http://127.0.0.1/*"},
        )
        self.assertNotIn("https://*.google.com/*", manifest["host_permissions"])
        self.assertNotIn("cookies", manifest["permissions"])

    def test_cookie_capture_is_limited_to_gemini_requests(self) -> None:
        source = (EXTENSION / "service-worker.js").read_text()
        self.assertIn('const TARGET_PATTERN = "https://gemini.google.com/*"', source)
        self.assertIn('chrome.webRequest.onBeforeSendHeaders.addListener(', source)
        self.assertIn('["requestHeaders", "extraHeaders"]', source)

    def test_extension_contains_no_remote_script(self) -> None:
        for path in EXTENSION.glob("*.js"):
            if path.name == "config.js":
                continue
            source = path.read_text()
            self.assertNotRegex(source, r"(?:import|from)\s*['\"]https?://")


if __name__ == "__main__":
    unittest.main()
