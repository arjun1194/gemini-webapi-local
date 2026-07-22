from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from news_webapi.config import Settings
from news_webapi.errors import ConfigurationError


class SettingsTests(unittest.TestCase):
    def test_locale_is_derived_and_normalized(self) -> None:
        settings = Settings(language="en-IN", country="in")
        self.assertEqual(settings.locale.language, "en-IN")
        self.assertEqual(settings.locale.country, "IN")
        self.assertEqual(settings.locale.edition, "IN:en")

    def test_explicit_edition_and_secret_repr(self) -> None:
        settings = Settings(
            language="zh-Hant",
            country="TW",
            edition="TW:zh-Hant",
            local_api_key="do-not-render",
        )
        settings.validate()
        self.assertEqual(settings.locale.edition, "TW:zh-Hant")
        self.assertNotIn("do-not-render", repr(settings))

    def test_non_loopback_bind_is_rejected(self) -> None:
        with self.assertRaisesRegex(ConfigurationError, "localhost"):
            Settings(host="0.0.0.0").validate()

    def test_environment_values_are_typed(self) -> None:
        environment = {
            "NEWS_WEB_PORT": "9000",
            "NEWS_WEB_LANGUAGE": "hi",
            "NEWS_WEB_COUNTRY": "IN",
            "NEWS_WEB_REQUESTS_PER_MINUTE": "12",
            "NEWS_WEB_RETRY_ATTEMPTS": "0",
        }
        with patch.dict(os.environ, environment, clear=True):
            settings = Settings.from_env()
        self.assertEqual(settings.port, 9000)
        self.assertEqual(settings.locale.edition, "IN:hi")
        self.assertEqual(settings.requests_per_minute, 12)
        self.assertEqual(settings.retry_attempts, 0)


if __name__ == "__main__":
    unittest.main()
