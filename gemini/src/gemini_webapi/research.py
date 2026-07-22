"""Named codecs for Gemini Web's private Deep Research payloads."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any


DEEP_RESEARCH_STATUS_RPC = "kwDCne"
DEEP_RESEARCH_BOOTSTRAP_RPC = "ku4Jyf"
BARD_ACTIVITY_RPC = "ESY5D"
READ_CHAT_RPC = "hNvQHb"

_RESEARCH_ID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)
_CHAT_ID_RE = re.compile(r"\bc_[A-Za-z0-9_]+\b")
_URL_RE = re.compile(r"^https?://")


@dataclass(frozen=True, slots=True)
class ResearchStatusSnapshot:
    upstream_research_id: str
    state: str
    done: bool
    notes: tuple[str, ...]
    conversation_id: str | None = None


def extract_research_plan(candidate_data: list[object]) -> dict[str, object] | None:
    metadata: dict[str, object] | None = None
    payload: list[object] | None = None
    for key in ("56", "57"):
        found = _find_dict_with_key(candidate_data, key)
        value = found.get(key) if found else None
        if found is not None and isinstance(value, list):
            metadata = found
            payload = value
            break
    if metadata is None or payload is None:
        return None

    title = _nested(payload, 0)
    raw_steps = _nested(payload, 1, default=[])
    steps: list[str] = []
    if isinstance(raw_steps, list):
        for step in raw_steps:
            if not isinstance(step, list):
                continue
            label = _nested(step, 1)
            body = _nested(step, 2)
            if isinstance(label, str) and isinstance(body, str):
                steps.append(f"{label}: {body}")
            elif isinstance(body, str):
                steps.append(body)
            elif isinstance(label, str):
                steps.append(label)

    query = _nested(payload, 1, 0, 2)
    eta_text = _nested(payload, 2)
    confirm_prompt = _nested(payload, 3, 0)
    modify_prompt = _first_string(_nested(payload, 5))
    upstream_id = _first_match(candidate_data, _RESEARCH_ID_RE)
    return {
        "upstream_research_id": upstream_id,
        "title": title if isinstance(title, str) else None,
        "query": query if isinstance(query, str) else None,
        "steps": tuple(steps),
        "eta_text": eta_text if isinstance(eta_text, str) else None,
        "confirm_prompt": (
            confirm_prompt if isinstance(confirm_prompt, str) else "Start research"
        ),
        "modify_prompt": modify_prompt,
    }


def extract_research_id(data: object) -> str | None:
    """Return Gemini's pollable Deep Research UUID when it is present.

    Current plan responses may omit this identifier and only return it after
    the one-time confirmation request, so absence is a valid planning state.
    """

    return _first_match(data, _RESEARCH_ID_RE)


def extract_research_status(payload: object) -> ResearchStatusSnapshot | None:
    data = (
        payload[0]
        if isinstance(payload, list) and payload and isinstance(payload[0], list)
        else payload
    )
    upstream_id = _first_match(data, _RESEARCH_ID_RE)
    if not upstream_id:
        return None
    strings = [item for item in _walk(data) if isinstance(item, str) and item]
    done = any("immersive_entry_chip" in item for item in strings)
    awaiting = any("deep_research_confirmation_content" in item for item in strings)
    state = "completed" if done else "awaiting_confirmation" if awaiting else "running"
    conversation_id = _first_match(data, _CHAT_ID_RE)
    excluded = {upstream_id, conversation_id}
    notes: list[str] = []
    for item in strings:
        text = item.strip()
        if (
            len(text) < 12
            or text in excluded
            or text in notes
            or _URL_RE.match(text)
        ):
            continue
        notes.append(text)
        if len(notes) == 12:
            break
    return ResearchStatusSnapshot(
        upstream_research_id=upstream_id,
        state=state,
        done=done,
        notes=tuple(notes),
        conversation_id=conversation_id,
    )


def extract_latest_chat_text(payload: object) -> str | None:
    turns = _nested(payload, 0, default=[])
    if not isinstance(turns, list):
        return None
    for turn in turns:
        candidates = _nested(turn, 3, 0, default=[])
        if not isinstance(candidates, list):
            continue
        for candidate in candidates:
            if not isinstance(candidate, list):
                continue
            if _nested(candidate, 8, 0) != 2:
                continue
            text = _nested(candidate, 1, 0)
            if isinstance(text, str) and text:
                return text
    return None


def _walk(value: Any):
    yield value
    if isinstance(value, list):
        for child in value:
            yield from _walk(child)
    elif isinstance(value, dict):
        for child in value.values():
            yield from _walk(child)


def _first_match(value: Any, pattern: re.Pattern[str]) -> str | None:
    for item in _walk(value):
        if isinstance(item, str):
            match = pattern.search(item)
            if match:
                return match.group(0)
    return None


def _find_dict_with_key(value: Any, key: str) -> dict[str, object] | None:
    for item in _walk(value):
        if isinstance(item, dict) and key in item:
            return item
    return None


def _first_string(value: Any) -> str | None:
    for item in _walk(value):
        if isinstance(item, str) and item:
            return item
    return None


def _nested(value: Any, *path: int, default: Any = None) -> Any:
    current = value
    for key in path:
        if not isinstance(current, list) or key >= len(current):
            return default
        current = current[key]
    return current
