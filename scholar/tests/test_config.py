from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from scholar_webapi.config import Settings
from scholar_webapi.errors import ConfigurationError


class ConfigTests(unittest.TestCase):
    def test_environment_settings_and_safe_defaults(self) -> None:
        with patch.dict(
            os.environ,
            {
                "SCHOLAR_WEB_LANGUAGE": "en-IN",
                "SCHOLAR_WEB_REQUESTS_PER_MINUTE": "5",
                "SCHOLAR_WEB_MAX_BATCH_SIZE": "2",
            },
            clear=True,
        ):
            settings = Settings.from_env()
        self.assertEqual(settings.language, "en-IN")
        self.assertEqual(settings.requests_per_minute, 5)
        self.assertEqual(settings.max_batch_size, 2)
        self.assertEqual(settings.host, "127.0.0.1")

    def test_non_local_bind_and_high_automation_rates_are_rejected(self) -> None:
        with self.assertRaises(ConfigurationError):
            Settings(host="0.0.0.0").validate()
        with self.assertRaises(ConfigurationError):
            Settings(requests_per_minute=11).validate()
        with self.assertRaises(ConfigurationError):
            Settings(max_batch_size=6).validate()
        with self.assertRaises(ConfigurationError):
            Settings(transport="chrome").validate()

    def test_chrome_transport_requires_a_long_pairing_token(self) -> None:
        settings = Settings(
            transport="chrome",
            chrome_bridge_token="a" * 48,
            chrome_bridge_port=8878,
        )
        settings.validate()
        self.assertNotIn("a" * 48, repr(settings))


if __name__ == "__main__":
    unittest.main()
