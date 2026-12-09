from __future__ import annotations

from typing import Any


_FIELD_EQUIVALENTS = {
    "gpu.utilization": {"gpu_utilization"},
    "gpu.clock": {"gpu_clock"},
    "gpu.hotspot_temperature": {"gpu_hotspot_temperature"},
    "memory.system_capacity": {"system_memory"},
    "memory.frequency": {"memory_clock"},
    "cpu_temperature": {"power_thermal.cpu_temperature"},
    "gpu_temperature": {"power_thermal.gpu_temperature"},
    "power_thermal.storage_temperature": {"storage_temperature"},
}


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
    semantic_fields.update(
        str(item.get("target_attribute", "")).removeprefix("attributes.")
        for item in hardware_profile.get("semantic_mappings", [])
    )
    semantic_fields.update(
        str(item.get("sensor_id", ""))
        for item in hardware_profile.get("recognized_sensors", [])
    )
    matched = {
        field
        for field in contract_fields
        if field in semantic_fields
        or bool(_FIELD_EQUIVALENTS.get(field, set()) & semantic_fields)
    }
    return sorted(matched)


def validate_required_fields(
    required: tuple[str, ...],
    present: list[str],
) -> list[str]:
    present_fields = set(present)
    return [field for field in required if field not in present_fields]
