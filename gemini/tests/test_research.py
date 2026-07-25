from __future__ import annotations

import json
import time
import unittest

from gemini_webapi.client import GeminiClient
from gemini_webapi.config import Settings
from gemini_webapi.errors import UpstreamError
from gemini_webapi.models import (
    HIGH_THINKING_LEVEL,
    LOW_THINKING_LEVEL,
    ConversationState,
    DiscoveredModel,
    ModelCatalog,
    ModelMode,
    ResearchStatus,
    resolve_model,
    resolve_thinking_level,
)
from gemini_webapi.research import (
    BARD_ACTIVITY_RPC,
    DEEP_RESEARCH_BOOTSTRAP_RPC,
    DEEP_RESEARCH_STATUS_RPC,
    READ_CHAT_RPC,
)


UPSTREAM_RESEARCH_ID = "123e4567-e89b-12d3-a456-426614174000"


class ModelAndThinkingTests(unittest.TestCase):
    def test_current_picker_names_map_to_independent_base_modes(self) -> None:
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
        expected = {
            "gemini-3.6-flash": ModelMode.FAST,
            "gemini-3.6-thinking": ModelMode.THINKING,
            "gemini-3.1-pro": ModelMode.PRO,
        }
        for model_id, mode in expected.items():
            with self.subTest(model_id=model_id):
                spec, default_level = resolve_model(model_id, catalog)
                self.assertEqual(spec.mode, mode)
                expected_level = (
                    HIGH_THINKING_LEVEL
                    if mode is ModelMode.THINKING
                    else LOW_THINKING_LEVEL
                )
                self.assertEqual(default_level, expected_level)
                self.assertEqual(
                    resolve_thinking_level(
                        default_level, extended_thinking=True
                    ),
                    HIGH_THINKING_LEVEL,
                )

    def test_conflicting_stable_and_legacy_thinking_inputs_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            resolve_thinking_level(
                LOW_THINKING_LEVEL,
                extended_thinking=True,
                thinking_level=LOW_THINKING_LEVEL,
            )

    def test_deep_research_rejects_unverified_model_combinations(self) -> None:
        client = GeminiClient(
            Settings(cookie_header="SID=synthetic"),
            transport=_ResearchTransport(),  # type: ignore[arg-type]
        )
        with self.assertRaisesRegex(ValueError, "Pro model"):
            client.register_research(
                "Research safely",
                model="gemini-web-fast",
                extended_thinking=True,
                idempotency_key="unsupported-research-model",
            )


def _stream_frame(*, plan: bool, response_id: str) -> bytes:
    candidate: list[object | None] = [None] * 13
    candidate[0] = f"choice-{response_id}"
    candidate[1] = ["Research plan ready" if plan else "Research started"]
    if plan:
        candidate[2] = {
            "56": [
                "Impact of local AI tools",
                [[None, "Find sources", "local AI tools"]],
                "About 5 minutes",
                ["Start research"],
                None,
                ["Modify the plan"],
            ],
        }
    else:
        candidate[2] = {"research_id": UPSTREAM_RESEARCH_ID}
    payload: list[object | None] = [None] * 5
    payload[1] = ["c_research", response_id]
    payload[4] = [candidate]
    return (json.dumps([["wrb.fr", None, json.dumps(payload)]]) + "\n").encode()


def _batch_frame(rpc_id: str, payload: object) -> bytes:
    return (json.dumps([["wrb.fr", rpc_id, json.dumps(payload)]]) + "\n").encode()


class _ResearchTransport:
    def __init__(self) -> None:
        self.generate_calls: list[dict[str, object]] = []
        self.batch_calls: list[str] = []
        self.fail_start = False

    def stream_generate(
        self,
        prompt: str,
        *,
        mode: object,
        thinking_level: int,
        state: ConversationState | None,
        attachments: tuple[object, ...],
        deep_research: bool = False,
        model_id: str | None = None,
        model_capacity: int = 2,
    ):
        self.generate_calls.append(
            {
                "prompt": prompt,
                "mode": mode,
                "thinking_level": thinking_level,
                "state": state,
                "deep_research": deep_research,
                "model_id": model_id,
                "model_capacity": model_capacity,
            }
        )
        if state is not None and self.fail_start:
            raise UpstreamError("synthetic dropped start")
        yield _stream_frame(plan=state is None, response_id="r_plan" if state is None else "r_start")

    def batch_execute(self, payloads: tuple[object, ...]):
        rpc_id = payloads[0].rpc_id
        self.batch_calls.append(rpc_id)
        if rpc_id == BARD_ACTIVITY_RPC:
            return (_batch_frame(rpc_id, []),)
        if rpc_id == DEEP_RESEARCH_BOOTSTRAP_RPC:
            return (_batch_frame(rpc_id, []),)
        if rpc_id == DEEP_RESEARCH_STATUS_RPC:
            return (
                _batch_frame(
                    rpc_id,
                    [[UPSTREAM_RESEARCH_ID, "c_research", "immersive_entry_chip", "Report ready"]],
                ),
            )
        if rpc_id == READ_CHAT_RPC:
            candidate: list[object | None] = [None] * 9
            candidate[0] = "choice-final"
            candidate[1] = ["# Final report\n\nCited result."]
            candidate[8] = [2]
            turn: list[object | None] = [None] * 4
            turn[3] = [[candidate]]
            return (_batch_frame(rpc_id, [[turn]]),)
        raise AssertionError(rpc_id)


class DeepResearchLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        settings = Settings(cookie_header="SID=synthetic")
        self.transport = _ResearchTransport()
        self.client = GeminiClient(settings, transport=self.transport)  # type: ignore[arg-type]

    def wait_for(self, research_id: str, status: ResearchStatus):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            info = self.client.get_research(research_id, refresh=False)
            if info.status is status:
                return info
            time.sleep(0.005)
        self.fail(f"research did not reach {status.value}")

    def test_register_plans_and_starts_in_background_then_polls_report(self) -> None:
        registered = self.client.register_research(
            "Research local AI tools",
            model="gemini-web-pro",
            extended_thinking=True,
            idempotency_key="local-ai-tools",
        )
        self.assertEqual(registered.status, ResearchStatus.PLANNING)
        self.assertIsNone(registered.plan)

        queued = self.wait_for(registered.id, ResearchStatus.QUEUED)
        assert queued.plan is not None
        self.assertEqual(queued.plan.steps, ("Find sources: local AI tools",))
        self.assertEqual(queued.plan.upstream_research_id, UPSTREAM_RESEARCH_ID)
        self.assertEqual(self.transport.generate_calls[0]["thinking_level"], 0)
        self.assertTrue(self.transport.generate_calls[0]["deep_research"])
        self.assertEqual(
            self.transport.generate_calls[1]["state"],
            ConversationState("c_research", "r_plan", "choice-r_plan"),
        )

        completed = self.client.get_research(registered.id)
        self.assertEqual(completed.status, ResearchStatus.COMPLETED)
        self.assertIsNone(completed.result_text)
        completed = self.client.get_research_response(registered.id)
        self.assertEqual(completed.result_text, "# Final report\n\nCited result.")
        self.assertEqual(
            self.transport.batch_calls,
            [
                BARD_ACTIVITY_RPC,
                DEEP_RESEARCH_BOOTSTRAP_RPC,
                DEEP_RESEARCH_STATUS_RPC,
                DEEP_RESEARCH_STATUS_RPC,
                READ_CHAT_RPC,
            ],
        )

    def test_dropped_background_start_is_not_replayed(self) -> None:
        self.transport.fail_start = True
        registered = self.client.register_research(
            "Research safely", idempotency_key="research-safely"
        )
        uncertain = self.wait_for(registered.id, ResearchStatus.STATE_UNCERTAIN)
        self.assertEqual(uncertain.failure_reason, "The upstream start outcome is unknown")
        self.assertEqual(len(self.transport.generate_calls), 2)
        self.assertEqual(
            self.client.get_research(registered.id).status,
            ResearchStatus.STATE_UNCERTAIN,
        )

        repeated = self.client.register_research(
            "Research safely", idempotency_key="research-safely"
        )
        self.assertEqual(repeated.id, registered.id)
        self.assertEqual(repeated.status, ResearchStatus.STATE_UNCERTAIN)
        self.assertEqual(len(self.transport.generate_calls), 2)

    def test_idempotency_key_cannot_be_reused_for_different_inputs(self) -> None:
        first = self.client.register_research(
            "Research topic one", idempotency_key="stable-key"
        )
        with self.assertRaises(ValueError):
            self.client.register_research(
                "Research topic two", idempotency_key="stable-key"
            )
        self.assertEqual(self.client.get_research(first.id, refresh=False).id, first.id)


if __name__ == "__main__":
    unittest.main()
