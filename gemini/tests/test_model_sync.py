from __future__ import annotations

import unittest

from gemini_webapi.model_sync import parse_model_sync_payload
from gemini_webapi.models import (
    HIGH_THINKING_LEVEL,
    DiscoveredModel,
    ModelCatalog,
    ModelMode,
)


class ModelCatalogTests(unittest.TestCase):
    def test_live_selector_models_replace_generic_fallbacks(self) -> None:
        catalog = ModelCatalog()
        catalog.update(
            (
                DiscoveredModel("3.6 Flash", "All-around help", "fbb127bbb056c959"),
                DiscoveredModel(
                    "3.6 Thinking",
                    "Solves complex problems",
                    "5bf011840784117a",
                ),
                DiscoveredModel("3.1 Pro", "Advanced math & code", "9d8ca3786ebdfbea"),
            ),
            complete=True,
        )

        self.assertEqual(
            [model.id for model in catalog.models()],
            ["gemini-3.6-flash", "gemini-3.6-thinking", "gemini-3.1-pro"],
        )
        flash, _ = catalog.resolve("gemini-web-fast")
        thinking, level = catalog.resolve("gemini-web-thinking")
        self.assertEqual(flash.id, "gemini-3.6-flash")
        self.assertEqual(flash.upstream_model_id, "fbb127bbb056c959")
        self.assertEqual(thinking.mode, ModelMode.THINKING)
        self.assertEqual(level, HIGH_THINKING_LEVEL)

    def test_future_selector_name_needs_no_allowlist_change(self) -> None:
        catalog = ModelCatalog()
        catalog.update(
            (DiscoveredModel("4.0 Ultra", "Newest model", "1234567890abcdef"),),
            complete=False,
        )

        model, _ = catalog.resolve("gemini-4.0-ultra")
        self.assertEqual(model.mode, ModelMode.AUTO)
        self.assertEqual(model.display_name, "4.0 Ultra")

    def test_partial_sync_retains_generic_fallbacks_for_missing_families(self) -> None:
        catalog = ModelCatalog()
        catalog.update(
            (DiscoveredModel("3.6 Flash", "All-around help", "fbb127bbb056c959"),),
            complete=False,
        )

        self.assertEqual(
            [model.id for model in catalog.models()],
            ["gemini-3.6-flash", "gemini-web-thinking", "gemini-web-pro"],
        )


class ModelSyncPayloadTests(unittest.TestCase):
    def test_payload_is_translated_to_owned_models(self) -> None:
        sync = parse_model_sync_payload(
            {
                "version": 1,
                "source": "gemini-webapi-chrome",
                "targetUrl": "https://gemini.google.com/app",
                "complete": True,
                "models": [
                    {
                        "displayName": "3.6 Flash",
                        "description": "All-around help",
                        "upstreamModelId": "fbb127bbb056c959",
                    }
                ],
            }
        )
        self.assertTrue(sync.complete)
        self.assertEqual(sync.models[0].display_name, "3.6 Flash")

    def test_payload_rejects_unbounded_or_unexpected_fields(self) -> None:
        with self.assertRaisesRegex(ValueError, "unexpected fields"):
            parse_model_sync_payload(
                {
                    "version": 1,
                    "source": "gemini-webapi-chrome",
                    "targetUrl": "https://gemini.google.com/app",
                    "complete": False,
                    "models": [],
                    "extra": True,
                }
            )


if __name__ == "__main__":
    unittest.main()
