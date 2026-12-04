from __future__ import annotations

from typing import Any


def detect_entities(hardware_profile: dict[str, Any]) -> list[str]:
    entities = set(str(item) for item in hardware_profile.get("hardware_categories", []))
    semantics = hardware_profile.get("column_semantics", [])
    for item in semantics:
        entity = item.get("entity")
        if entity:
            entities.add(str(entity))
    if any(
        str(item.get("canonical_field", "")).endswith("_id")
        for item in semantics
    ):
        entities.add("device")
    return sorted(entities)
