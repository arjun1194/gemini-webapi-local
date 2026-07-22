"""Opt-in one-shot Deep Research registration smoke test.

This test deliberately starts at most one upstream research job and never retries
an ambiguous start. It is excluded from the default offline test discovery.
"""

from __future__ import annotations

import os
import time
import unittest

from gemini_webapi import GeminiClient, ResearchStatus


RUN_LIVE = os.environ.get("GEMINI_WEB_RUN_LIVE") == "1"


@unittest.skipUnless(RUN_LIVE, "set GEMINI_WEB_RUN_LIVE=1 to use the owner session")
class LiveDeepResearchTests(unittest.TestCase):
    def test_register_returns_immediately_and_background_worker_starts_once(self) -> None:
        client = GeminiClient()
        job = client.register_research(
            (
                "Research the current official Python documentation guidance for "
                "writing reliable unit tests, using Google Search and citing sources."
            ),
            model="gemini-3.1-pro",
            extended_thinking=True,
            idempotency_key="codex-live-research-v032-20260716",
        )
        self.assertEqual(job.status, ResearchStatus.PLANNING)

        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            job = client.get_research(job.id, refresh=False)
            if job.status not in {
                ResearchStatus.PLANNING,
                ResearchStatus.AWAITING_CONFIRMATION,
                ResearchStatus.STARTING,
            }:
                break
            time.sleep(0.5)

        self.assertIn(
            job.status,
            {
                ResearchStatus.QUEUED,
                ResearchStatus.RUNNING,
                ResearchStatus.COMPLETED,
            },
            msg=f"Deep Research registration ended in {job.status.value}: {job.failure_reason}",
        )
        self.assertIsNotNone(job.plan)


if __name__ == "__main__":
    unittest.main()
