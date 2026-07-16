"""Codec for Gemini Web's private positional StreamGenerate protocol.

All brittle array offsets live in this module. The public client and HTTP server
use named types and never depend on these positions directly.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
import json
import secrets
import uuid

from .errors import ProtocolError
from .models import (
    Candidate,
    ConversationState,
    ModelMode,
    ParsedSnapshot,
    ResearchPlan,
)
from .research import extract_research_id, extract_research_plan


RPC_ID = "RxAFq"
STREAM_GENERATE_PATH = (
    "/_/BardChatUi/data/assistant.lamda.BardFrontendService/StreamGenerate"
)
REQUEST_FIELD_COUNT = 102


@dataclass(frozen=True, slots=True)
class BatchRPC:
    rpc_id: str
    payload: str
    identifier: str = "generic"

    def serialize(self) -> list[object | None]:
        return [self.rpc_id, self.payload, None, self.identifier]


@dataclass(frozen=True, slots=True)
class UpstreamAttachment:
    """Private upload reference; repr never exposes the opaque upstream value."""

    reference: str
    filename: str
    mime_type: str

    def __repr__(self) -> str:
        return (
            "UpstreamAttachment(reference='<redacted>', "
            f"filename={self.filename!r}, mime_type={self.mime_type!r})"
        )


def build_stream_generate_form(
    prompt: str,
    *,
    mode: ModelMode,
    thinking_level: int,
    language: str,
    state: ConversationState | None = None,
    xsrf_token: str | None = None,
    attachments: Iterable[UpstreamAttachment] = (),
    deep_research: bool = False,
    request_uuid: str | None = None,
) -> dict[str, str]:
    """Build the form fields expected by the generated Google RPC client."""

    if not prompt:
        raise ValueError("Prompt must not be empty")
    if not 0 <= thinking_level <= 4:
        raise ValueError("Thinking level must be between 0 and 4")

    state = state or ConversationState()
    request: list[object | None] = [None] * REQUEST_FIELD_COUNT

    # Field mappings verified against Gemini Web's current generated bundle.
    attachment_data = [
        [[attachment.reference], attachment.filename]
        for attachment in attachments
    ]
    request[0] = [prompt, 0, None, attachment_data or None, None, None, 0]
    request[1] = [language]
    request[2] = [
        state.conversation_id,
        state.response_id,
        state.choice_id,
        None,
        None,
        None,
        None,
        None,
        None,
        "",
    ]
    if deep_research:
        # Deep Research is a server-side agent lifecycle. These fields are
        # generated per plan/start request and must never be reused for retry.
        request[3] = "!" + secrets.token_urlsafe(2600)
        request[4] = uuid.uuid4().hex
    request[6] = [1] if deep_research else [0]
    request[7] = 1
    request[10] = 1
    request[11] = 0
    request[17] = [[thinking_level]]
    request[18] = 0
    request[27] = 1
    request[30] = [4]
    request[41] = [1] if deep_research else [2]
    if deep_research:
        request[49] = 1
    request[53] = 0
    if deep_research:
        request[54] = [[[[[1]]]]]
        request[55] = [[1]]
    request[59] = request_uuid or str(uuid.uuid4()).upper()
    request[61] = []
    request[68] = 2 if deep_research else 1
    request[79] = int(mode)

    outer = [None, json.dumps(request, separators=(",", ":"), ensure_ascii=False)]
    form = {
        "f.req": json.dumps(outer, separators=(",", ":"), ensure_ascii=False)
    }
    if xsrf_token:
        form["at"] = xsrf_token
    return form


def iter_payloads(lines: Iterable[bytes | str]) -> Iterator[list[object | None]]:
    """Decode `wrb.fr` stream frames, ignoring size and anti-XSSI lines."""

    for raw_line in lines:
        line = raw_line.decode("utf-8", errors="replace") if isinstance(raw_line, bytes) else raw_line
        line = line.strip()
        if not line.startswith("["):
            continue
        try:
            envelope = json.loads(line)
        except json.JSONDecodeError:
            # Gemini occasionally emits unrelated partial telemetry records.
            continue
        for record in _walk_records(envelope):
            if len(record) < 3 or record[0] != "wrb.fr":
                continue
            # Current streamed endpoint responses may omit the RPC id (null)
            # because the URL already identifies the only operation. Older
            # builds echo RxAFq. Reject every other non-null id.
            if record[1] not in {RPC_ID, None}:
                continue
            encoded = record[2]
            if not isinstance(encoded, str) or not encoded:
                continue
            try:
                payload = json.loads(encoded)
            except json.JSONDecodeError as exc:
                raise ProtocolError("Gemini returned a malformed StreamGenerate frame") from exc
            if isinstance(payload, list):
                yield payload


def parse_snapshot(payload: list[object | None]) -> ParsedSnapshot | None:
    """Map a private response snapshot into named, typed fields."""

    candidates_value = _at(payload, 4)
    if not isinstance(candidates_value, list) or not candidates_value:
        return None

    candidates: list[Candidate] = []
    first_choice_id = ""
    research_plan: ResearchPlan | None = None
    upstream_research_id: str | None = None
    for raw_candidate in candidates_value:
        if not isinstance(raw_candidate, list):
            continue
        choice_id = _string_at(raw_candidate, 0)
        first_choice_id = first_choice_id or choice_id
        variants = _at(raw_candidate, 1)
        if not isinstance(variants, list):
            continue
        texts = [value for value in variants if isinstance(value, str) and value]
        if texts:
            candidates.append(Candidate(choice_id=choice_id, text=max(texts, key=len)))
        plan_data = extract_research_plan(raw_candidate)
        if plan_data is not None:
            research_plan = ResearchPlan(**plan_data)
        upstream_research_id = (
            extract_research_id(raw_candidate) or upstream_research_id
        )

    if not candidates and research_plan is None:
        return None

    state_value = _at(payload, 1)
    if isinstance(state_value, list):
        state = ConversationState(
            conversation_id=_string_at(state_value, 0),
            response_id=_string_at(state_value, 1),
            choice_id=candidates[0].choice_id if candidates else first_choice_id,
        )
    else:
        state = ConversationState(
            choice_id=candidates[0].choice_id if candidates else first_choice_id
        )
    return ParsedSnapshot(
        text=candidates[0].text if candidates else "",
        candidates=candidates,
        state=state,
        research_plan=research_plan,
        upstream_research_id=upstream_research_id,
    )


def iter_rpc_payloads(
    lines: Iterable[bytes | str], rpc_id: str
) -> Iterator[list[object | None] | dict[str, object]]:
    """Decode one named batchexecute RPC without exposing positional data."""

    for raw_line in lines:
        line = raw_line.decode("utf-8", errors="replace") if isinstance(raw_line, bytes) else raw_line
        line = line.strip()
        if not line.startswith("["):
            continue
        try:
            envelope = json.loads(line)
        except json.JSONDecodeError:
            continue
        for record in _walk_records(envelope):
            if len(record) < 3 or record[0] != "wrb.fr" or record[1] != rpc_id:
                continue
            encoded = record[2]
            if not isinstance(encoded, str) or not encoded:
                continue
            try:
                payload = json.loads(encoded)
            except json.JSONDecodeError as exc:
                raise ProtocolError(
                    f"Gemini returned a malformed {rpc_id} response frame"
                ) from exc
            if isinstance(payload, (list, dict)):
                yield payload


def iter_snapshots(lines: Iterable[bytes | str]) -> Iterator[ParsedSnapshot]:
    for payload in iter_payloads(lines):
        snapshot = parse_snapshot(payload)
        if snapshot is not None:
            yield snapshot


class IncrementalTextProjector:
    """Turn mutable upstream snapshots into append-only text deltas.

    Gemini sends the whole answer-so-far and can rewrite its trailing text. A
    small holdback prevents most rewrites from corrupting OpenAI-style streams.
    """

    def __init__(self, holdback: int = 32) -> None:
        if holdback < 0:
            raise ValueError("holdback must be non-negative")
        self._holdback = holdback
        self._snapshot = ""
        self._emitted = 0

    @property
    def text(self) -> str:
        return self._snapshot

    def update(self, snapshot: str) -> str:
        if snapshot[: self._emitted] != self._snapshot[: self._emitted]:
            raise ProtocolError(
                "Gemini rewrote text that had already been streamed; retry without streaming"
            )
        self._snapshot = snapshot
        safe_end = max(self._emitted, len(snapshot) - self._holdback)
        delta = snapshot[self._emitted : safe_end]
        self._emitted = safe_end
        return delta

    def finish(self) -> str:
        delta = self._snapshot[self._emitted :]
        self._emitted = len(self._snapshot)
        return delta


def _walk_records(value: object) -> Iterator[list[object]]:
    if not isinstance(value, list):
        return
    if value and value[0] == "wrb.fr":
        yield value
        return
    for child in value:
        if isinstance(child, list):
            yield from _walk_records(child)


def _at(values: list[object | None], index: int) -> object | None:
    return values[index] if index < len(values) else None


def _string_at(values: list[object | None], index: int) -> str:
    value = _at(values, index)
    return value if isinstance(value, str) else ""
