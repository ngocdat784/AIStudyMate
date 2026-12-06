from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pandas as pd
from jsonschema.exceptions import SchemaError
from jsonschema.validators import validator_for

from app.services.hardware_knowledge_base import (
    load_knowledge_json,
    normalize_unit_label,
)
from app.services.hardware_measurement_intelligence import normalize_measurement


def _normalize_metric_name(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value).casefold()).strip()


_METRIC_REGISTRY = load_knowledge_json(
    "dictionaries/monitoring_metric_dictionary.json"
)["metrics"]
_METRIC_ALIASES = {
    _normalize_metric_name(alias): item
    for item in _METRIC_REGISTRY
    for alias in [item["canonical_metric"], *item["aliases"]]
}
_METRIC_UNIT_DIMENSIONS = {
    "temperature": "temperature",
    "cpu.temperature": "temperature",
    "gpu.temperature": "temperature",
    "storage.temperature": "temperature",
    "voltage": "voltage",
    "fan.speed": "rotation",
    "memory.used": "information",
    "memory.clock": "frequency",
}
_TELEMETRY_RECORD_SCHEMA = load_knowledge_json(
    "schemas/telemetry_record_schema.json"
)


def _column_key(value: Any) -> str:
    return _normalize_metric_name(value).replace(" ", "_")


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    try:
        missing = pd.isna(value)
    except (TypeError, ValueError):
        missing = False
    if isinstance(missing, bool) and missing:
        return ""
    return str(value).strip()


def _as_number(value: Any) -> int | float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    text = _as_text(value)
    if not re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", text):
        return None
    number = float(text)
    return int(number) if number.is_integer() else number


def _json_value(value: Any) -> Any:
    if value is None:
        return None
    try:
        missing = pd.isna(value)
    except (TypeError, ValueError):
        missing = False
    if isinstance(missing, bool) and missing:
        return None
    if hasattr(value, "item") and callable(value.item):
        return value.item()
    if hasattr(value, "isoformat") and callable(value.isoformat):
        return value.isoformat()
    return value


def _column_name(columns: list[Any], *keys: str) -> str | None:
    normalized = {_column_key(column): str(column) for column in columns}
    for key in keys:
        if key in normalized:
            return normalized[key]
    return None


def _attributes(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip():
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return {"raw": value}
        return parsed if isinstance(parsed, dict) else {"raw": value}
    return {}


def extract_document_metadata(
    frames: list[pd.DataFrame],
) -> dict[str, Any]:
    source_values: dict[str, str] = {}
    resource_attributes: dict[str, str] = {}
    collection_timestamp: str | None = None

    for frame in frames:
        for line in frame.attrs.get("document_metadata_lines", []):
            for item in str(line).lstrip("# ").split(";"):
                key, separator, value = item.partition("=")
                normalized_key = _column_key(key)
                value = value.strip()
                if not separator or not value:
                    continue
                source_values[key.strip()] = value
                if normalized_key in {
                    "host",
                    "hostname",
                    "host_name",
                    "computer",
                    "computer_name",
                }:
                    resource_attributes["host.name"] = value
                elif normalized_key in {
                    "collected",
                    "collected_at",
                    "collection_time",
                    "collection_timestamp",
                }:
                    parsed_timestamp = pd.to_datetime(
                        value,
                        format="mixed",
                        errors="coerce",
                        utc=True,
                    )
                    if not pd.isna(parsed_timestamp):
                        collection_timestamp = value

    return {
        "source_values": source_values,
        "resource_attributes": resource_attributes,
        "collection_timestamp_raw": collection_timestamp,
        "timestamp_scope": (
            "document"
            if collection_timestamp is not None
            else None
        ),
    }


def normalize_telemetry_frames(
    frames: list[pd.DataFrame],
    profiles: list[dict[str, Any]],
    *,
    filename: str,
    document_metadata: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    document_metadata = document_metadata or extract_document_metadata(frames)
    document_resource_attributes = document_metadata.get(
        "resource_attributes",
        {},
    )
    document_timestamp = document_metadata.get("collection_timestamp_raw")
    for table_index, dataframe in enumerate(frames, start=1):
        if dataframe.empty:
            continue
        columns = list(dataframe.columns)
        metric_column = _column_name(
            columns,
            "metric_name",
            "__name__",
            "sensor_name",
            "metric",
            "sensor",
        )
        value_column = _column_name(
            columns,
            "value",
            "metric_value",
            "sensor_value",
            "reading",
            "current",
        )
        device_column = _column_name(
            columns,
            "device",
            "device_name",
            "hardware_device",
            "device_id",
        )
        if metric_column is None or value_column is None:
            continue

        unit_column = _column_name(columns, "unit", "units", "metric_unit", "reading_unit")
        timestamp_column = _column_name(
            columns,
            "timestamp",
            "event_timestamp",
            "event_time",
            "time",
            "collected_at",
            "time_unix_nano",
        )
        start_timestamp_column = _column_name(
            columns,
            "start_timestamp",
            "start_time_unix_nano",
        )
        type_column = _column_name(columns, "metric_type", "instrument_type")
        temporality_column = _column_name(columns, "temporality", "aggregation_temporality")
        monotonic_column = _column_name(columns, "monotonic", "is_monotonic")
        attributes_column = _column_name(
            columns,
            "attributes",
            "metric_attributes",
            "labels",
            "label_set",
        )
        resource_column = _column_name(columns, "resource_attributes", "resource_labels")
        scope_column = _column_name(
            columns,
            "scope_name",
            "instrumentation_scope",
            "instrumentation_scope_name",
        )
        scope_version_column = _column_name(
            columns,
            "scope_version",
            "instrumentation_scope_version",
        )
        schema_url_column = _column_name(columns, "schema_url")
        event_id_column = _column_name(columns, "event_id", "event_identifier")
        event_type_column = _column_name(columns, "event_type")
        severity_column = _column_name(columns, "severity", "event_severity")
        source_row_column = _column_name(columns, "_source_row_start")
        if (
            metric_column.casefold() == "name"
            and not any((
                unit_column,
                timestamp_column,
                type_column,
                attributes_column,
                profiles,
            ))
        ):
            continue

        for row_index, row in dataframe.iterrows():
            metric_name = _as_text(row[metric_column])
            if not metric_name:
                continue
            metric = _METRIC_ALIASES.get(_normalize_metric_name(metric_name))
            raw_value = _json_value(row[value_column])
            raw_unit = (
                _as_text(row[unit_column]) or None
                if unit_column
                else None
            )
            expected_unit_dimension = (
                _METRIC_UNIT_DIMENSIONS.get(metric["canonical_metric"])
                if metric
                else None
            )
            measurement = normalize_measurement(
                raw_value,
                raw_unit,
                expected_dimension=expected_unit_dimension,
            )
            try:
                display_unit = normalize_unit_label(raw_unit)
            except ValueError:
                display_unit = None
            unit_dimension = measurement["unit_dimension"]
            unit_normalization_status = {
                "normalized": "normalized",
                "missing_unit": "missing",
                "ambiguous_unit": "ambiguous",
                "conflicting_units": "ambiguous",
                "unsupported_unit": "unsupported",
                "incompatible_unit": "incompatible",
                "invalid_conversion": "incompatible",
                "invalid_numeric": "invalid",
            }.get(measurement["status"], "unsupported")
            unit_compatibility = (
                "unknown"
                if not unit_dimension or not expected_unit_dimension
                else measurement["unit_compatibility"]
            )
            metric_attributes = (
                _attributes(row[attributes_column])
                if attributes_column
                else {}
            )
            device_label = (
                _as_text(row[device_column])
                if device_column
                and metric_column.casefold()
                in {"sensor", "sensor_name", "metric_name"}
                else ""
            )
            if device_label:
                metric_attributes.setdefault(
                    "hardware.device_label",
                    device_label,
                )
                if _column_key(device_column) == "device_id":
                    metric_attributes.setdefault(
                        "hardware.identifiers.device_id",
                        device_label,
                    )
            for source_column, target in (
                (event_id_column, "telemetry.event_id"),
                (event_type_column, "telemetry.event_type"),
                (severity_column, "telemetry.severity"),
            ):
                if source_column:
                    value = _as_text(row[source_column])
                    if value:
                        metric_attributes.setdefault(target, value)
            row_number = row_index + 2
            if source_row_column is not None:
                source_start = _as_number(row[source_row_column])
                if source_start is not None:
                    row_number = int(source_start) + row_index
            record: dict[str, Any] = {
                "source_filename": Path(filename).name,
                "source_profile": profiles[0]["id"] if profiles else "unknown",
                "source_table": table_index,
                "source_row": int(row_number),
                "metric_name_raw": metric_name,
                "canonical_metric": metric["canonical_metric"] if metric else None,
                "canonical_attribute": metric["attribute"] if metric else None,
                "value_raw": raw_value,
                "numeric_value": _as_number(raw_value),
                "normalized_value": measurement["normalized_value"],
                "conversion_applied": measurement["conversion_applied"],
                "conversion_method": measurement["conversion_method"],
                "conversion_rule_id": measurement["conversion_rule_id"],
                "conversion_rule_version": measurement[
                    "conversion_rule_version"
                ],
                "unit_dimension": unit_dimension,
                "unit_raw": raw_unit,
                "unit_normalized": display_unit,
                "normalized_unit": measurement["normalized_unit"],
                "unit_normalization_status": unit_normalization_status,
                "unit_compatibility": unit_compatibility,
                "timestamp_raw": (
                    _json_value(row[timestamp_column])
                    if timestamp_column and _as_text(row[timestamp_column])
                    else document_timestamp
                ),
                "start_timestamp_raw": (
                    _json_value(row[start_timestamp_column])
                    if start_timestamp_column
                    else None
                ),
                "metric_type": (
                    "exponential_histogram"
                    if type_column
                    and _as_text(row[type_column]).casefold() == "exponentialhistogram"
                    else (
                        _as_text(row[type_column]).casefold()
                        if type_column and _as_text(row[type_column]).casefold()
                        in {"gauge", "counter", "sum", "histogram", "summary"}
                        else "unknown"
                    )
                ),
                "temporality": (
                    _as_text(row[temporality_column]).casefold()
                    if temporality_column and _as_text(row[temporality_column]).casefold()
                    in {"delta", "cumulative"}
                    else "unspecified"
                ),
                "monotonic": (
                    row[monotonic_column]
                    if monotonic_column and isinstance(row[monotonic_column], bool)
                    else None
                ),
                "attributes": metric_attributes,
                "resource_attributes": {
                    **document_resource_attributes,
                    **(
                        _attributes(row[resource_column])
                        if resource_column
                        else {}
                    ),
                },
                "scope_name": _as_text(row[scope_column]) or None if scope_column else None,
                "scope_version": (
                    _as_text(row[scope_version_column]) or None
                    if scope_version_column
                    else None
                ),
                "schema_url": _as_text(row[schema_url_column]) or None if schema_url_column else None,
                "raw_source_line": _as_text(row["Source Line"]) or None if "Source Line" in row else None,
                "raw_data_point": (
                    _json_value(row["Raw Data Point"])
                    if "Raw Data Point" in row
                    else None
                ),
            }
            records.append(record)
    return records


def validate_telemetry_records(records: list[dict[str, Any]]) -> dict[str, Any]:
    validator = validator_for(_TELEMETRY_RECORD_SCHEMA)(
        _TELEMETRY_RECORD_SCHEMA
    )
    errors = [
        {
            "record_index": index,
            "path": list(error.absolute_path),
            "message": error.message,
        }
        for index, record in enumerate(records)
        for error in validator.iter_errors(record)
    ]
    return {
        "status": "valid" if not errors else "invalid",
        "schema_id": _TELEMETRY_RECORD_SCHEMA["$id"],
        "record_count": len(records),
        "valid_record_count": len(records) - len({
            error["record_index"] for error in errors
        }),
        "invalid_record_count": len({
            error["record_index"] for error in errors
        }),
        "errors": errors[:100],
    }


def validate_instance_against_schema(
    instance: Any,
    schema: dict[str, Any],
) -> dict[str, Any]:
    if not isinstance(schema, dict):
        raise ValueError("JSON Schema must be a JSON object.")
    validator_class = validator_for(schema)
    try:
        validator_class.check_schema(schema)
    except SchemaError as error:
        raise ValueError(f"Invalid JSON Schema: {error.message}") from error
    validator = validator_class(schema)
    errors = sorted(
        validator.iter_errors(instance),
        key=lambda error: list(error.absolute_path),
    )
    return {
        "valid": not errors,
        "schema_dialect": schema.get("$schema"),
        "errors": [
            {
                "path": list(error.absolute_path),
                "message": error.message,
            }
            for error in errors[:100]
        ],
    }


def detect_telemetry_source_profiles(
    filename: str,
    frames: list[pd.DataFrame],
    *,
    prometheus_exposition: bool = False,
    opentelemetry_json: bool = False,
) -> list[dict[str, Any]]:
    filename_lower = Path(filename).name.casefold()
    extension = Path(filename).suffix.casefold()
    headers = {
        _column_key(column)
        for frame in frames
        for column in frame.columns
    }
    values = {
        _as_text(value).casefold()
        for frame in frames
        for column in frame.columns
        for value in frame[column].head(100).tolist()
        if _as_text(value)
    }
    profiles: list[dict[str, Any]] = []

    def add(
        profile_id: str,
        standard_id: str | None,
        basis: str,
        evidence: list[str],
        confidence: str,
    ) -> None:
        profiles.append({
            "id": profile_id,
            "standard_id": standard_id,
            "detected": True,
            "evidence_validated": confidence == "high",
            "basis": basis,
            "confidence": confidence,
            "evidence": evidence,
        })

    if prometheus_exposition:
        add("prometheus_exposition", "PROMETHEUS", "format_parser", ["Prometheus sample syntax"], "high")
    if opentelemetry_json:
        add("opentelemetry_metrics_json", "OTEL_HARDWARE", "structured_payload", ["resourceMetrics and scopeMetrics"], "high")
    if extension == ".parquet":
        add("apache_arrow_parquet", "ARROW_PARQUET", "container_format", [".parquet extension"], "high")

    hwmon_fields = sorted(
        header for header in headers
        if re.fullmatch(r"(?:temp|in|fan|curr|power|energy)\d+_(?:input|label|alarm)", header)
    )
    sysfs_values = sorted(
        value for value in values
        if "/sys/class/hwmon/" in value or "/sys/devices/" in value
    )
    if hwmon_fields:
        add(
            "linux_hwmon_sysfs",
            "LINUX_HWMON",
            "structural_signature",
            hwmon_fields[:10],
            "high",
        )
    if sysfs_values:
        add(
            "linux_sysfs",
            "LINUX_SYSFS",
            "structural_signature",
            sysfs_values[:10],
            "high",
        )

    wmi_values = sorted(value for value in values if re.search(r"\bwin32_[a-z0-9_]+", value))
    wmi_headers = headers & {"namespace", "class", "instance", "property"}
    if wmi_values or {"namespace", "class"} <= wmi_headers:
        add(
            "windows_wmi_cim",
            "WINDOWS_WMI_CIM",
            "structural_signature",
            (wmi_values + sorted(wmi_headers))[:10],
            "high",
        )

    perf_values = sorted(
        value for value in values
        if re.search(r"\\[^\\]+\\[^\\]+", value)
    )
    perf_headers = headers & {"counter_path", "counter_name", "counter"}
    if perf_values or "counter_path" in perf_headers:
        add(
            "windows_performance_counters",
            "WINDOWS_PERF_COUNTERS",
            "structural_signature",
            (perf_values + sorted(perf_headers))[:10],
            "high",
        )

    lhm_fields = headers & {
        "hardware", "identifier", "sensortype", "sensor_type", "parent",
    }
    if {"hardware", "identifier"} <= lhm_fields and (
        "sensortype" in lhm_fields or "sensor_type" in lhm_fields
    ):
        add(
            "librehardwaremonitor_report",
            "LIBREHARDWAREMONITOR",
            "structural_signature",
            sorted(lhm_fields),
            "high",
        )

    report_fields = headers & {"sensor", "sensor_name", "current", "minimum", "maximum", "average"}
    report_layout = (
        bool({"current", "minimum", "maximum", "average"} <= report_fields)
        and bool({"sensor", "sensor_name"} & report_fields)
    )
    if report_layout and "hwinfo" in filename_lower:
        add("hwinfo_report", "HWINFO_REPORT", "filename_and_report_layout", sorted(report_fields), "high")
    elif "hwinfo" in filename_lower:
        add("hwinfo_report", "HWINFO_REPORT", "filename", [Path(filename).name], "low")
    if report_layout and "aida64" in filename_lower:
        add("aida64_report", "AIDA64_REPORT", "filename_and_report_layout", sorted(report_fields), "high")
    elif "aida64" in filename_lower:
        add("aida64_report", "AIDA64_REPORT", "filename", [Path(filename).name], "low")

    sensor_table_fields = headers & {
        "sensor",
        "value",
        "unit",
        "device",
    }
    if {"sensor", "value", "unit", "device"} <= sensor_table_fields:
        add(
            "generic_sensor_csv",
            None,
            "structural_signature",
            sorted(sensor_table_fields),
            "high",
        )

    nvme_health_fields = headers & {
        "available_spare", "percentage_used", "power_on_hours",
        "power_cycles", "media_errors", "unsafe_shutdowns",
    }
    if len(nvme_health_fields) >= 3:
        add(
            "nvme_health_log",
            "NVME_HEALTH_LOG",
            "structural_signature",
            sorted(nvme_health_fields),
            "high",
        )
    return profiles
