from __future__ import annotations

import json
from pathlib import Path
import unittest


POSTMAN = Path(__file__).parents[1] / "postman"


def _requests(items):
    for item in items:
        if "request" in item:
            yield item
        yield from _requests(item.get("item", []))


class PostmanTests(unittest.TestCase):
    def test_collection_and_environment_cover_all_routes(self) -> None:
        collection = json.loads(
            (
                POSTMAN
                / "Google Scholar Web API Local.postman_collection.json"
            ).read_text()
        )
        environment = json.loads(
            (
                POSTMAN
                / "Google Scholar Web API Local.postman_environment.json"
            ).read_text()
        )
        requests = list(_requests(collection["item"]))
        raws = {
            item["request"]["url"]["raw"]
            for item in requests
        }
        self.assertEqual(len(requests), 14)
        for fragment in (
            "/v1/search?",
            "/v1/search:batch",
            "/citations?",
            "/related?",
            "/versions?",
            "/citation?",
            "/citation/export?",
            "/v1/authors:search?",
            "/articles/",
        ):
            self.assertTrue(
                any(fragment in raw for raw in raws),
                fragment,
            )
        keys = {item["key"] for item in environment["values"]}
        self.assertIn("scholarBaseUrl", keys)
        self.assertIn("scholarApiKey", keys)
        self.assertIn("scholarPaperId", keys)
        secret = next(
            item
            for item in environment["values"]
            if item["key"] == "scholarApiKey"
        )
        self.assertEqual(secret["type"], "secret")


if __name__ == "__main__":
    unittest.main()
