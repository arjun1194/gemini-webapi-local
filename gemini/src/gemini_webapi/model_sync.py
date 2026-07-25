"""Validated Gemini selector metadata from the local Chrome companion."""

from __future__ import annotations

from dataclasses import dataclass

from .cookie_sync import SYNC_SOURCE, SYNC_TARGET_URL
from .models import DiscoveredModel


MAX_SYNC_MODELS = 32


@dataclass(frozen=True, slots=True)
class ModelSync:
    models: tuple[DiscoveredModel, ...]
    complete: bool


def parse_model_sync_payload(payload: object) -> ModelSync:
    if not isinstance(payload, dict):
        raise ValueError("model sync body must be an object")
    expected_keys = {"version", "source", "targetUrl", "complete", "models"}
    if set(payload) != expected_keys:
        raise ValueError("model sync body contains unexpected fields")
    if payload.get("version") != 1:
        raise ValueError("unsupported model sync version")
    if payload.get("source") != SYNC_SOURCE:
        raise ValueError("invalid model sync source")
    if payload.get("targetUrl") != SYNC_TARGET_URL:
        raise ValueError("model sync target must be Gemini Web")
    complete = payload.get("complete")
    if not isinstance(complete, bool):
        raise ValueError("model sync complete must be a boolean")
    records = payload.get("models")
    if not isinstance(records, list) or not records:
        raise ValueError("model sync must contain at least one model")
    if len(records) > MAX_SYNC_MODELS:
        raise ValueError("model sync contains too many models")

    models: list[DiscoveredModel] = []
    for record in records:
        if not isinstance(record, dict) or set(record) != {
            "displayName",
            "description",
            "upstreamModelId",
        }:
            raise ValueError(
                "each synced model must contain only displayName, description, "
                "and upstreamModelId"
            )
        display_name = record.get("displayName")
        description = record.get("description")
        upstream_model_id = record.get("upstreamModelId")
        if not all(
            isinstance(value, str)
            for value in (display_name, description, upstream_model_id)
        ):
            raise ValueError("synced model fields must be strings")
        models.append(
            DiscoveredModel(
                display_name=display_name,
                description=description,
                upstream_model_id=upstream_model_id,
            )
        )
    return ModelSync(tuple(models), complete)
