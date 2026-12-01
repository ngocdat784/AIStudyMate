from __future__ import annotations

from collections import defaultdict
from typing import Any

import pandas as pd

from app.services.hardware_domain_validation import normalize_lane_width


_LINK_FIELDS = {
    "pcie.generation": "generation",
    "pcie.link_speed": "link_speed",
    "pcie.max_lane_width": "max_lane_width",
    "pcie.negotiated_lane_width": "negotiated_lane_width",
}
_RELATIONSHIP_KEYS = {
    "pci.bdf",
    "pci_vendor_id",
    "pci_device_id",
    "hardware.identifiers.device_id",
    "hardware.device_label",
    "nvme.serial_number",
    "nvme.controller_id",
    "pcie.m2.socket",
    "pcie.slot_id",
    "pcie.root_port",
    "nvme.namespace_id",
}
_PLACEHOLDER_VALUES = {"", "-", "n/a", "na", "none", "null", "unknown"}
_MAX_TIME_SERIES_POINTS = 500


def _target_columns(mapping: dict[str, str]) -> dict[str, str]:
    return {
        target.removeprefix("attributes."): source
        for source, target in mapping.items()
    }


def _clean_value(value: Any) -> str | None:
    if value is None or pd.isna(value):
        return None
    result = str(value).strip()
    if result.casefold() in _PLACEHOLDER_VALUES:
        return None
    return result


def analyze_connectivity_links(
    sheets: list[tuple[str, pd.DataFrame, dict[str, str]]],
) -> dict[str, Any]:
    links: list[dict[str, Any]] = []
    for sheet_name, dataframe, mapping in sheets:
        target_to_column = _target_columns(mapping)
        source_columns = {
            field: target_to_column.get(field)
            for field in _LINK_FIELDS
        }
        source_columns = {
            field: column
            for field, column in source_columns.items()
            if column in dataframe.columns
        }
        if not source_columns:
            continue
        device_column = next(
            (
                target_to_column[field]
                for field in (
                    "hardware.device_label",
                    "pci.bdf",
                    "nvme.serial_number",
                    "nvme.controller_id",
                )
                if field in target_to_column
                and target_to_column[field] in dataframe.columns
            ),
            None,
        )
        for row_index, row in dataframe.iterrows():
            observed = {
                output_name: _clean_value(row[column])
                for field, output_name in _LINK_FIELDS.items()
                if (column := source_columns.get(field)) is not None
            }
            if not any(value is not None for value in observed.values()):
                continue
            maximum = observed.get("max_lane_width")
            negotiated = observed.get("negotiated_lane_width")
            maximum_normalized = normalize_lane_width(maximum)
            negotiated_normalized = normalize_lane_width(negotiated)
            inconsistent = (
                maximum_normalized is not None
                and negotiated_normalized is not None
                and negotiated_normalized > maximum_normalized
            )
            links.append({
                "source_sheet": sheet_name,
                "source_row": int(row_index) + 1,
                "device": (
                    _clean_value(row[device_column])
                    if device_column
                    else None
                ),
                **observed,
                "raw_max_lane_width": observed.get("max_lane_width"),
                "raw_negotiated_lane_width": observed.get(
                    "negotiated_lane_width"
                ),
                "normalized_max_lane_width": normalize_lane_width(
                    observed.get("max_lane_width")
                ),
                "normalized_negotiated_lane_width": normalize_lane_width(
                    observed.get("negotiated_lane_width")
                ),
                "state": "inconsistent" if inconsistent else "observed",
            })
    return {
        "records": links,
        "record_count": len(links),
        "inconsistent_count": sum(
            item["state"] == "inconsistent" for item in links
        ),
    }


def analyze_cross_sheet_relationships(
    sheets: list[tuple[str, pd.DataFrame, dict[str, str]]],
) -> dict[str, Any]:
    relationships: list[dict[str, Any]] = []
    for source_index, (source_name, source_df, source_mapping) in enumerate(sheets):
        source_columns = _target_columns(source_mapping)
        for target_name, target_df, target_mapping in sheets[source_index + 1:]:
            target_columns = _target_columns(target_mapping)
            shared_targets = (
                set(source_columns) & set(target_columns) & _RELATIONSHIP_KEYS
            )
            for target in sorted(shared_targets):
                source_column = source_columns[target]
                target_column = target_columns[target]
                if (
                    source_column not in source_df.columns
                    or target_column not in target_df.columns
                ):
                    continue
                source_values: dict[str, list[int]] = defaultdict(list)
                target_values: dict[str, list[int]] = defaultdict(list)
                for row_index, value in source_df[source_column].items():
                    normalized = _clean_value(value)
                    if normalized is not None:
                        source_values[normalized.casefold()].append(
                            int(row_index) + 1
                        )
                for row_index, value in target_df[target_column].items():
                    normalized = _clean_value(value)
                    if normalized is not None:
                        target_values[normalized.casefold()].append(
                            int(row_index) + 1
                        )
                matched_values = sorted(
                    key
                    for key in set(source_values) & set(target_values)
                    if (
                        len(source_values[key]) == 1
                        or len(target_values[key]) == 1
                    )
                )
                if matched_values:
                    row_pairs = [
                        {
                            "source_row": source_row,
                            "target_row": target_row,
                        }
                        for value in matched_values
                        for source_row in source_values[value]
                        for target_row in target_values[value]
                    ]
                    relationships.append({
                        "source_sheet": source_name,
                        "target_sheet": target_name,
                        "relationship_type": "shared_identifier",
                        "key_attribute": target,
                        "source_column": source_column,
                        "target_column": target_column,
                        "matched_row_pairs": row_pairs,
                        "match_count": len(row_pairs),
                        "evidence_basis": (
                            "Exact value match in the same canonical identifier "
                            "field with at least one unique side; repeated rows "
                            "on the other side are treated as observations."
                        ),
                    })
            for alias_source, alias_target in (
                ("hardware.device_label", "nvme.controller_id"),
                ("hardware.identifiers.device_id", "nvme.controller_id"),
            ):
                source_column = source_columns.get(alias_source)
                target_column = target_columns.get(alias_target)
                if (
                    source_column not in source_df.columns
                    or target_column not in target_df.columns
                ):
                    continue
                source_values: dict[str, list[int]] = defaultdict(list)
                target_values: dict[str, list[int]] = defaultdict(list)
                for row_index, value in source_df[source_column].items():
                    normalized = _clean_value(value)
                    if normalized is not None:
                        source_values[normalized.casefold()].append(
                            int(row_index) + 1
                        )
                for row_index, value in target_df[target_column].items():
                    normalized = _clean_value(value)
                    if normalized is not None:
                        target_values[normalized.casefold()].append(
                            int(row_index) + 1
                        )
                matched_values = sorted(
                    set(source_values) & set(target_values)
                )
                if not matched_values:
                    continue
                row_pairs = [
                    {"source_row": source_row, "target_row": target_row}
                    for value in matched_values
                    for source_row in source_values[value]
                    for target_row in target_values[value]
                ]
                relationships.append({
                    "source_sheet": source_name,
                    "target_sheet": target_name,
                    "relationship_type": "shared_identifier",
                    "key_attribute": alias_target,
                    "source_column": source_column,
                    "target_column": target_column,
                    "matched_row_pairs": row_pairs,
                    "match_count": len(row_pairs),
                    "evidence_basis": (
                        "Exact cross-domain identifier match between a hardware "
                        "device label or storage device identifier and an NVMe "
                        "controller ID."
                    ),
                })
            m2_protocol_column = source_columns.get("pcie.m2.protocol")
            if (
                m2_protocol_column in source_df.columns
                and "nvme" in target_name.casefold()
                and any(
                    field.startswith("nvme.")
                    for field in target_columns
                )
            ):
                compatible_rows = [
                    int(row_index) + 1
                    for row_index, value in source_df[
                        m2_protocol_column
                    ].items()
                    if "nvme" in str(value).casefold()
                ]
                if compatible_rows:
                    relationships.append({
                        "source_sheet": source_name,
                        "target_sheet": target_name,
                        "relationship_type": "declared_protocol_compatibility",
                        "key_attribute": "pcie.m2.protocol",
                        "source_column": m2_protocol_column,
                        "target_column": None,
                        "matched_row_pairs": [],
                        "source_rows": compatible_rows,
                        "match_count": len(compatible_rows),
                        "evidence_basis": (
                            "M.2 rows explicitly declare NVMe and the target "
                            "worksheet contains NVMe-mapped fields; this does "
                            "not establish device identity."
                        ),
                    })
    return {
        "relationships": relationships,
        "relationship_count": len(relationships),
        "linked_row_pair_count": sum(
            len(item.get("matched_row_pairs", []))
            for item in relationships
        ),
    }


def analyze_connectivity_time_series(
    sheets: list[tuple[str, pd.DataFrame, dict[str, str]]],
    sensor_readings: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    series: list[dict[str, Any]] = []
    metrics = {
        "pcie.generation",
        "pcie.link_speed",
        "pcie.negotiated_lane_width",
        "nvme.namespace_count_reported",
    }
    for sheet_name, dataframe, mapping in sheets:
        target_columns = _target_columns(mapping)
        timestamp_column = next(
            (
                target_columns[field]
                for field in ("sensor.timestamp", "timestamp")
                if field in target_columns
                and target_columns[field] in dataframe.columns
            ),
            None,
        )
        if timestamp_column is None:
            continue
        device_column = next(
            (
                target_columns[field]
                for field in (
                    "pci.bdf",
                    "hardware.device_label",
                    "nvme.serial_number",
                    "nvme.controller_id",
                )
                if field in target_columns
                and target_columns[field] in dataframe.columns
            ),
            None,
        )
        for metric in sorted(metrics & set(target_columns)):
            metric_column = target_columns[metric]
            observations = []
            for row_index, row in dataframe.iterrows():
                timestamp = _clean_value(row[timestamp_column])
                value = _clean_value(row[metric_column])
                if timestamp is None or value is None:
                    continue
                parsed_timestamp = pd.to_datetime(
                    timestamp,
                    errors="coerce",
                    utc=True,
                )
                if pd.isna(parsed_timestamp):
                    continue
                observations.append((
                    parsed_timestamp,
                    {
                        "timestamp_raw": timestamp,
                        "timestamp_utc": parsed_timestamp.isoformat(),
                        "source_row": int(row_index) + 1,
                        "value": value,
                        "device": (
                            _clean_value(row[device_column])
                            if device_column
                            else None
                        ),
                    },
                ))
            observations.sort(key=lambda item: item[0])
            if observations:
                points = [item[1] for item in observations]
                series.append({
                    "source_sheet": sheet_name,
                    "metric": metric,
                    "source_column": metric_column,
                    "timestamp_column": timestamp_column,
                    "ordering_timezone": (
                        "UTC; timezone-naive source values are interpreted as UTC"
                    ),
                    "point_count": len(points),
                    "status": (
                        "available" if len(points) >= 2 else "insufficient_data"
                    ),
                    "truncated": len(points) > _MAX_TIME_SERIES_POINTS,
                    "points": points[:_MAX_TIME_SERIES_POINTS],
                })
    if sensor_readings:
        grouped_sensors: dict[
            tuple[str, str, str | None, str | None],
            list[dict[str, Any]],
        ] = defaultdict(list)
        for reading in sensor_readings:
            timestamp = reading.get("timestamp")
            sensor = reading.get("sensor_name") or reading.get("sensor_type")
            if timestamp and sensor and reading.get("raw_value") is not None:
                grouped_sensors[
                    (
                        str(reading["source_sheet"]),
                        str(sensor),
                        reading.get("device"),
                        reading.get("sensor_id"),
                    )
                ].append(reading)
        for (
            sheet_name,
            sensor_name,
            device,
            sensor_id,
        ), readings in sorted(
            grouped_sensors.items(),
            key=lambda item: tuple(value or "" for value in item[0]),
        ):
            points = []
            for reading in readings:
                timestamp = pd.to_datetime(
                    reading["timestamp"],
                    errors="coerce",
                    utc=True,
                )
                if pd.isna(timestamp):
                    continue
                points.append({
                    "timestamp_raw": reading["timestamp"],
                    "timestamp_utc": timestamp.isoformat(),
                    "source_row": reading.get("source_row"),
                    "value": str(reading["raw_value"]),
                    "device": reading.get("device"),
                    "unit": reading.get("unit"),
                })
            points.sort(key=lambda item: item["timestamp_utc"])
            if points:
                series.append({
                    "source_sheet": sheet_name,
                    "metric": f"sensor:{sensor_name}",
                    "device": device,
                    "sensor_id": sensor_id,
                    "source_column": None,
                    "timestamp_column": None,
                    "ordering_timezone": (
                        "UTC; timezone-naive source values are interpreted as UTC"
                    ),
                    "point_count": len(points),
                    "status": (
                        "available" if len(points) >= 2 else "insufficient_data"
                    ),
                    "truncated": len(points) > _MAX_TIME_SERIES_POINTS,
                    "points": points[:_MAX_TIME_SERIES_POINTS],
                })
    point_count = sum(
        item["point_count"]
        for item in series
        if item["status"] == "available"
    )
    available_series_count = sum(
        item["status"] == "available" for item in series
    )
    return {
        "series": series,
        "series_count": available_series_count,
        "point_count": point_count,
        "timestamped_observation_count": sum(
            len(item["points"]) for item in series
        ),
        "status": "available" if available_series_count else "insufficient_data",
    }

