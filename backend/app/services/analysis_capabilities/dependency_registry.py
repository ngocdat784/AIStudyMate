from __future__ import annotations

from typing import Any


def missing_dependencies(
    dependencies: tuple[str, ...],
    available: set[str],
) -> list[str]:
    return [dependency for dependency in dependencies if dependency not in available]


def available_dependencies(profile: dict[str, Any]) -> set[str]:
    available = {"file_profile"}
    if profile.get("structure", {}).get("row_count", 0) > 0:
        available.add("tabular_records")
    if profile.get("temporal", {}).get("has_timestamp"):
        available.add("timestamps")
    return available
