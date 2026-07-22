from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import unittest

from scholar_webapi.chrome_bridge import ChromeBridge
from scholar_webapi.errors import HumanVerificationRequiredError


class ChromeBridgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bridge = ChromeBridge(
            port=0,
            token="a" * 48,
            request_timeout_seconds=2,
        )

    def tearDown(self) -> None:
        self.bridge.close()

    def test_authenticated_job_round_trip(self) -> None:
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(
                self.bridge.request,
                "search_page",
                "https://scholar.google.com/scholar?q=research",
            )
            job = self.bridge.next_job(1)
            self.assertIsNotNone(job)
            assert job is not None
            self.assertTrue(
                self.bridge.submit(
                    job.id,
                    {
                        "status": "completed",
                        "payload": {
                            "kind": "search_page",
                            "items": [],
                            "estimated_total": 0,
                            "next_start": None,
                        },
                    },
                )
            )
            self.assertEqual(future.result()["kind"], "search_page")
        self.assertTrue(self.bridge.authorized("a" * 48))
        self.assertFalse(self.bridge.authorized("b" * 48))

    def test_human_challenge_requires_explicit_retry(self) -> None:
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(
                self.bridge.request,
                "search_page",
                "https://scholar.google.com/scholar?q=research",
            )
            job = self.bridge.next_job(1)
            assert job is not None
            self.bridge.submit(job.id, {"status": "human_verification_required"})
            with self.assertRaises(HumanVerificationRequiredError):
                future.result()


if __name__ == "__main__":
    unittest.main()
