"""Secret-safe structural diagnostics for private protocol drift."""

from __future__ import annotations

from collections.abc import Iterable
import json


_VISIBLE_TRANSPORT_STRINGS = {"wrb.fr", "RxAFq", "generic"}


def redacted_stream_report(lines: Iterable[bytes | str]) -> dict[str, object]:
    """Describe response structure without exposing any arbitrary string value."""

    records: list[dict[str, object]] = []
    json_lines = 0
    for raw_line in lines:
        line = raw_line.decode("utf-8", errors="replace") if isinstance(raw_line, bytes) else raw_line
        line = line.strip()
        if not line.startswith("["):
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        json_lines += 1
        for record in _walk_records(value):
            rpc_id = record[1] if len(record) > 1 and isinstance(record[1], str) else None
            encoded = record[2] if len(record) > 2 else None
            payload: object = None
            if isinstance(encoded, str):
                try:
                    payload = json.loads(encoded)
                except json.JSONDecodeError:
                    payload = {"encoded_string_length": len(encoded)}
            records.append(
                {
                    "rpc_id": rpc_id,
                    "record_length": len(record),
                    "payload": _shape(payload, depth=0),
                }
            )
    return {"json_lines": json_lines, "records": records}


def _shape(value: object, *, depth: int) -> object:
    if depth >= 8:
        return {"type": type(value).__name__}
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        if value in _VISIBLE_TRANSPORT_STRINGS:
            return value
        return {"type": "str", "length": len(value)}
    if isinstance(value, list):
        non_null = {
            str(index): _shape(item, depth=depth + 1)
            for index, item in enumerate(value)
            if item is not None
        }
        return {"type": "list", "length": len(value), "non_null": non_null}
    if isinstance(value, dict):
        return {
            "type": "dict",
            "length": len(value),
            "values": [_shape(item, depth=depth + 1) for item in value.values()],
        }
    return {"type": type(value).__name__}


def _walk_records(value: object):
    if not isinstance(value, list):
        return
    if value and value[0] == "wrb.fr":
        yield value
        return
    for child in value:
        if isinstance(child, list):
            yield from _walk_records(child)

