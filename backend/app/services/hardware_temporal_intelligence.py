from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from app.services.hardware_knowledge_base import load_knowledge_json
from app.services.telemetry_interoperability import (
    validate_instance_against_schema,
)

HARDWARE_TEMPORAL_ANALYZER_VERSION = "1.0.0"
_MAX_OUTPUT_SERIES = 100
_MAX_OUTPUT_POINTS = 500
_QUALITY_STATUSES = {
    "valid",
    "unknown",
    "invalid",
    "not_measured",
    "not_applicable",
}
_OUTPUT_SCHEMA = load_knowledge_json(
    "schemas/hardware_temporal_analysis_schema.json"
)


def _measurement_signature(record: dict[str, Any]) -> tuple[Any, ...]:
    value = record.get("normalized_value")
    unit = record.get("normalized_unit")
    if value is None:
        value = record.get("value")
        unit = record.get("unit")
    numeric_value = round(float(value), 9) if value is not None else None
    return (
        numeric_value,
        str(unit).casefold() if unit is not None else None,
        record.get("quality_status"),
    )


def _utc_datetime(value: datetime | str) -> datetime:
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def analyze_hardware_telemetry(
    records: list[dict[str, Any]],
    *,
    timezone_name: str,
    sampling_interval_seconds: int | None,
    allowed_lateness_seconds: int = 0,
) -> dict[str, Any]:
    if sampling_interval_seconds is not None and sampling_interval_seconds <= 0:
        raise ValueError("sampling_interval_seconds must be positive.")
    if allowed_lateness_seconds < 0:
        raise ValueError("allowed_lateness_seconds cannot be negative.")

    quality_counts = Counter(
        str(record.get("quality_status", "unknown"))
        for record in records
    )
    if any(status not in _QUALITY_STATUSES for status in quality_counts):
        raise ValueError("Telemetry contains an unsupported quality_status.")

    keys: dict[tuple[str, str, datetime], list[dict[str, Any]]] = defaultdict(list)
    for record in records:
        observed_at = _utc_datetime(record["observed_at"])
        keys[
            (
                str(record["device_id"]),
                str(record["metric"]),
                observed_at,
            )
        ].append(record)

    duplicate_count = sum(max(0, len(group) - 1) for group in keys.values())
    conflicting_duplicate_count = sum(
        1
        for group in keys.values()
        if len({_measurement_signature(item) for item in group}) > 1
    )
    conflicted_keys = {
        key
        for key, group in keys.items()
        if len({_measurement_signature(item) for item in group}) > 1
    }

    ordered_by_ingestion = sorted(
        records,
        key=lambda item: (
            _utc_datetime(item["ingested_at"]),
            int(item.get("id", 0)),
        ),
    )
    latest_observed: datetime | None = None
    out_of_order_count = 0
    late_arrival_count = 0
    for record in ordered_by_ingestion:
        observed_at = _utc_datetime(record["observed_at"])
        ingested_at = _utc_datetime(record["ingested_at"])
        if latest_observed is not None and observed_at < latest_observed:
            out_of_order_count += 1
        latest_observed = max(latest_observed or observed_at, observed_at)
        if observed_at < ingested_at - timedelta(
            seconds=allowed_lateness_seconds
        ):
            late_arrival_count += 1

    raw_units_by_series: dict[tuple[str, str], set[str]] = defaultdict(set)
    normalized_units_by_series: dict[tuple[str, str], set[str]] = defaultdict(set)
    incompatible_unit_series: set[tuple[str, str]] = set()
    for record in records:
        key = (str(record["device_id"]), str(record["metric"]))
        if record.get("unit"):
            raw_units_by_series[key].add(str(record["unit"]).casefold())
        if record.get("normalized_unit"):
            normalized_units_by_series[key].add(
                str(record["normalized_unit"]).casefold()
            )
        if record.get("conversion_metadata", {}).get(
            "unit_compatibility"
        ) != "compatible":
            incompatible_unit_series.add(key)
    inconsistent_unit_series = sorted(
        f"{device_id}:{metric}"
        for (device_id, metric), units in raw_units_by_series.items()
        if len(units) > 1
        and (
            len(normalized_units_by_series[(device_id, metric)]) != 1
            or (device_id, metric) in incompatible_unit_series
        )
    )

    grouped_points: dict[
        tuple[str, str, str | None],
        dict[datetime, list[dict[str, Any]]],
    ] = defaultdict(lambda: defaultdict(list))
    for key, group in keys.items():
        if key in conflicted_keys:
            continue
        record = group[0]
        if record.get("quality_status") != "valid":
            continue
        if (
            record.get("conversion_metadata", {}).get("unit_compatibility")
            == "incompatible"
        ):
            continue
        value = record.get("normalized_value")
        unit = record.get("normalized_unit")
        if value is None:
            value = record.get("value")
            unit = record.get("unit")
        if value is None:
            continue
        grouped_points[
            (key[0], key[1], str(unit) if unit is not None else None)
        ][key[2]].append({
            "value": float(value),
            "evidence_id": f"HTR-{record.get('id', 'unknown')}",
        })

    series = []
    missing_interval_count = 0
    for (device_id, metric, unit), timestamps in sorted(
        grouped_points.items(),
        key=lambda item: item[0],
    ):
        points = []
        ordered_timestamps = sorted(timestamps)
        for observed_at in ordered_timestamps:
            grouped = timestamps[observed_at]
            if len(grouped) != 1:
                continue
            points.append({
                "observed_at": observed_at.isoformat(),
                "value": grouped[0]["value"],
                "evidence_ids": [grouped[0]["evidence_id"]],
            })
        series_missing = 0
        if sampling_interval_seconds is not None:
            for previous, current in zip(ordered_timestamps, ordered_timestamps[1:]):
                elapsed = (current - previous).total_seconds()
                if elapsed > sampling_interval_seconds:
                    series_missing += max(
                        0,
                        int(elapsed // sampling_interval_seconds) - 1,
                    )
        missing_interval_count += series_missing
        values = [point["value"] for point in points]
        series.append({
            "device_id": device_id,
            "metric": metric,
            "unit": unit,
            "point_count": len(points),
            "start_observed_at": points[0]["observed_at"] if points else None,
            "end_observed_at": points[-1]["observed_at"] if points else None,
            "minimum": min(values) if values else None,
            "maximum": max(values) if values else None,
            "mean": sum(values) / len(values) if values else None,
            "start_value": values[0] if values else None,
            "end_value": values[-1] if values else None,
            "delta": values[-1] - values[0] if values else None,
            "direction": (
                "insufficient_data"
                if len(values) < 2
                else "increasing"
                if values[-1] > values[0]
                else "decreasing"
                if values[-1] < values[0]
                else "unchanged"
            ),
            "missing_interval_count": series_missing,
            "points": points[:_MAX_OUTPUT_POINTS],
            "truncated": len(points) > _MAX_OUTPUT_POINTS,
        })

    result = {
        "schema_version": "1.0.0",
        "output_schema_id": _OUTPUT_SCHEMA["$id"],
        "analyzer_id": "hardware_temporal_intelligence",
        "analyzer_version": HARDWARE_TEMPORAL_ANALYZER_VERSION,
        "status": "available" if series else "insufficient_data",
        "dataset_type": "hardware_telemetry",
        "timezone": timezone_name,
        "sampling_interval_seconds": sampling_interval_seconds,
        "allowed_lateness_seconds": allowed_lateness_seconds,
        "record_count": len(records),
        "usable_series_count": len(series),
        "quality_status_counts": dict(sorted(quality_counts.items())),
        "duplicate_record_count": duplicate_count,
        "conflicting_duplicate_group_count": conflicting_duplicate_count,
        "out_of_order_record_count": out_of_order_count,
        "late_arrival_count": late_arrival_count,
        "missing_interval_count": missing_interval_count,
        "inconsistent_unit_series_count": len(inconsistent_unit_series),
        "inconsistent_unit_series": inconsistent_unit_series,
        "inconsistent_unit_series_truncated": (
            len(inconsistent_unit_series) > _MAX_OUTPUT_SERIES
        ),
        "series": series[:_MAX_OUTPUT_SERIES],
        "series_truncated": len(series) > _MAX_OUTPUT_SERIES,
        "timestamp_policy": (
            "observed_at is the source observation time; ingested_at is server "
            "ingestion time. Both are normalized to UTC for ordering while the "
            "dataset timezone is retained as metadata."
        ),
        "duplicate_policy": (
            "Exact duplicates are counted and collapsed for statistics. "
            "Conflicting readings at the same device, metric, and observed_at "
            "are excluded from the series."
        ),
        "causality_policy": (
            "Temporal co-occurrence and trends are descriptive and do not "
            "establish causation."
        ),
    }
    validation = validate_instance_against_schema(result, _OUTPUT_SCHEMA)
    if not validation["valid"]:
        raise ValueError(
            "Hardware temporal analysis output failed schema validation: "
            f"{validation['errors']}"
        )
    return result
