from __future__ import annotations

import subprocess
import sys
import unittest


class CLITests(unittest.TestCase):
    def test_module_help_lists_primary_commands(self) -> None:
        result = subprocess.run(
            [sys.executable, "-m", "scholar_webapi", "--help"],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0)
        self.assertIn("search", result.stdout)
        self.assertIn("cited-by", result.stdout)
        self.assertIn("profile-article", result.stdout)


if __name__ == "__main__":
    unittest.main()
