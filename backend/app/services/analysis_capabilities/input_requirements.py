from __future__ import annotations

from typing import Any


def matched_fields(
    contract_fields: tuple[str, ...],
    profile: dict[str, Any],
) -> list[str]:
    hardware_profile = profile.get("hardware_profile", {})
    semantic_fields = {
        str(item.get("canonical_field", "")).removeprefix("attributes.")
        for item in hardware_profile.get("column_semantics", [])
    }
    semantic_fields.update(
        str(target).removeprefix("attributes.")
        for target in hardware_profile.get("column_mapping", {}).values()
    )
    return sorted(set(contract_fields) & semantic_fields)


def validate_required_fields(
    required: tuple[str, ...],
    present: list[str],
) -> list[str]:
    present_fields = set(present)
    return [field for field in required if field not in present_fields]
