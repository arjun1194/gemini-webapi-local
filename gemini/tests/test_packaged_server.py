from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from gemini_webapi.packaged_server import prepare_portable_runtime


class PackagedServerTests(unittest.TestCase):
    def test_first_run_pairs_adjacent_extension_without_a_cookie(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            extension = root / "chrome-extension"
            extension.mkdir()
            environment: dict[str, str] = {}

            extension_path, cookie_path, port = prepare_portable_runtime(
                root,
                environment,
            )

            self.assertEqual(extension_path, extension.resolve())
            self.assertFalse(cookie_path.exists())
            self.assertEqual(port, 8787)
            self.assertEqual(environment["GEMINI_WEB_COOKIE_FILE"], str(cookie_path))
            token = environment["GEMINI_WEB_COOKIE_SYNC_TOKEN"]
            self.assertGreaterEqual(len(token), 32)
            self.assertIn(token, (extension / "config.js").read_text())
            self.assertEqual(
                (root / "secrets" / "chrome-sync-token.txt").stat().st_mode
                & 0o777,
                0o600,
            )

    def test_existing_pairing_is_reused_on_restart(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "chrome-extension").mkdir()
            first_environment: dict[str, str] = {}
            second_environment: dict[str, str] = {}
            prepare_portable_runtime(root, first_environment)
            prepare_portable_runtime(root, second_environment)
            self.assertEqual(
                first_environment["GEMINI_WEB_COOKIE_SYNC_TOKEN"],
                second_environment["GEMINI_WEB_COOKIE_SYNC_TOKEN"],
            )


if __name__ == "__main__":
    unittest.main()
