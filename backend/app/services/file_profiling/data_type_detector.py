from __future__ import annotations

import re
from typing import Any


_BENCHMARK = re.compile(r"\b(benchmark|score|fps|throughput|latency)\b", re.I)
_MEASUREMENT = re.compile(
    r"\b(temperature|temp|fan|rpm|voltage|power|utilization|sensor|reading)\b",
    re.I,
)


def detect_value_types(tables: list[dict[str, Any]]) -> list[str]:
    return sorted({
        str(column.get("inferred_type", "unknown"))
        for table in tables
        for column in table.get("columns", [])
    })


def detect_data_types(
    tables: list[dict[str, Any]],
    records: list[dict[str, Any]],
    hardware_profile: dict[str, Any],
    *,
    has_timestamp: bool,
) -> list[str]:
    if not records:
        return ["unknown"]
    headers = [
        str(column.get("name", ""))
        for table in tables
        for column in table.get("columns", [])
    ]
    canonical_fields = {
        str(item.get("canonical_field", ""))
        for item in hardware_profile.get("column_semantics", [])
    }
    data_types: set[str] = set()
    if any(_BENCHMARK.search(header) for header in headers) or any(
        "benchmark" in field or "score" in field or "frames_per_second" in field
        for field in canonical_fields
    ):
        data_types.add("benchmark")
    if hardware_profile.get("hardware_categories"):
        data_types.add("inventory")
    if has_timestamp:
        data_types.add("snapshot")
        if any(_MEASUREMENT.search(header) for header in headers):
            data_types.add("time_series")
    elif any(_MEASUREMENT.search(header) for header in headers):
        data_types.add("telemetry")
    if any(
        re.search(r"\b(production|quantity|output|defects|downtime)\b", header, re.I)
        for header in headers
    ):
        data_types.add("production")
    if not data_types:
        data_types.add("static")
    elif not has_timestamp and "inventory" in data_types and "benchmark" not in data_types:
        data_types.add("static")
    return sorted(data_types)
