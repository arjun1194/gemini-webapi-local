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
        self.assertEqual(
            manifest["content_scripts"],
            [
                {
                    "matches": ["https://gemini.google.com/*"],
                    "js": ["model-sync.js"],
                    "run_at": "document_idle",
                }
            ],
        )

    def test_cookie_capture_is_limited_to_gemini_requests(self) -> None:
        source = (EXTENSION / "service-worker.js").read_text()
        self.assertIn('const TARGET_PATTERN = "https://gemini.google.com/*"', source)
        self.assertIn('chrome.webRequest.onBeforeSendHeaders.addListener(', source)
        self.assertIn('["requestHeaders", "extraHeaders"]', source)

    def test_pairing_rejection_stops_automatic_cookie_retries(self) -> None:
        source = (EXTENSION / "service-worker.js").read_text()
        self.assertIn("let pairingBlocked = false", source)
        self.assertIn("response.status === 401 || response.status === 403", source)
        self.assertIn("if (pairingBlocked) {\n    return;", source)
        self.assertIn(
            "The running server and this extension are not using the same pairing.",
            source,
        )
        self.assertIn(
            'message?.type === "sync-now"',
            source,
        )

    def test_cookie_sync_debounces_request_bursts_with_a_maximum_wait(self) -> None:
        source = (EXTENSION / "service-worker.js").read_text()
        self.assertIn("const SYNC_DEBOUNCE_MS = 750", source)
        self.assertIn("const SYNC_MAX_WAIT_MS = 5000", source)
        self.assertIn("const delay = Math.min(SYNC_DEBOUNCE_MS, maxWaitRemaining)", source)
        self.assertIn("clearTimeout(drainTimer)", source)
        self.assertIn("void drainCapturedHeader()", source)
        self.assertIn(
            "async function openGeminiForCapture() {\n  pairingBlocked = false;",
            source,
        )

    def test_extension_contains_no_remote_script(self) -> None:
        for path in EXTENSION.glob("*.js"):
            if path.name == "config.js":
                continue
            source = path.read_text()
            self.assertNotRegex(source, r"(?:import|from)\s*['\"]https?://")

    def test_model_catalog_uses_rendered_selector_contract(self) -> None:
        source = (EXTENSION / "model-sync.js").read_text()
        self.assertIn('gem-menu-item[data-mode-id]', source)
        self.assertIn('item.querySelector(".label")', source)
        self.assertIn('item.querySelector(".sublabel")', source)
        self.assertIn('type: "models-discovered"', source)
        self.assertNotIn("document.cookie", source)


if __name__ == "__main__":
    unittest.main()
