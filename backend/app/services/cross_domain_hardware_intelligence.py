from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any, Callable

import pandas as pd

from app.services.hardware_knowledge_base import (
    load_knowledge_json,
    normalize_unit_label,
)
from app.services.telemetry_interoperability import (
    validate_instance_against_schema,
)
from app.services.hardware_knowledge_graph import build_hardware_knowledge_graph


_OUTPUT_SCHEMA = load_knowledge_json(
    "schemas/cross_domain_hardware_intelligence_schema.json"
)
_REASONING_SCHEMA = load_knowledge_json(
    "schemas/hardware_cross_domain_reasoning_schema.json"
)
_UNIT_NORMALIZATION = load_knowledge_json(
    "dictionaries/unit_dictionary.json"
)["normalization"]
_UNIT_DIMENSIONS = {
    canonical.casefold(): dimension
    for dimension, units in _UNIT_NORMALIZATION.items()
    for canonical in units
}
_ANALYZER_DOMAINS = {
    "cpu": "cpu",
    "gpu": "gpu",
    "memory": "memory",
    "storage": "storage",
    "firmware": "firmware",
    "connectivity": "connectivity",
    "power": "power_thermal",
    "thermal": "power_thermal",
    "diagnostic": "diagnostic",
    "performance": "performance",
}
_TIMESTAMP_HEADERS = {
    "timestamp",
    "timestamp utc",
    "time",
    "date time",
    "sample time",
    "observed at",
    "collected at",
}
_DEVICE_HEADERS = {
    "device",
    "device name",
    "hardware device",
    "device label",
    "component",
    "component name",
}
_COMPATIBILITY_FIELDS: dict[str, tuple[str, ...]] = {
    "cpu_socket": (
        "cpu socket",
        "processor socket",
        "cpu socket type",
    ),
    "motherboard_socket": (
        "motherboard socket",
        "baseboard socket",
        "supported cpu socket",
        "supported processor socket",
    ),
    "installed_memory_generation": (
        "memory type",
        "ram type",
        "installed memory generation",
    ),
    "motherboard_memory_support": (
        "motherboard supported memory",
        "supported memory generation",
        "supported ram type",
        "memory support",
    ),
    "gpu_pcie_interface": (
        "gpu pcie interface",
        "graphics pcie interface",
        "gpu interface",
    ),
    "motherboard_pcie_support": (
        "motherboard pcie slots",
        "motherboard pcie support",
        "supported pcie interface",
        "pcie slot interface",
    ),
    "psu_capacity": (
        "psu capacity",
        "power supply capacity",
        "rated psu wattage",
    ),
    "system_power_requirement": (
        "total system power requirement",
        "minimum psu requirement",
        "required system power",
    ),
    "gpu_connector_requirement": (
        "gpu power connector required",
        "gpu connector requirement",
        "required gpu connector",
    ),
    "psu_available_connectors": (
        "psu available connectors",
        "available power connectors",
        "power supply connectors",
    ),
    "motherboard_form_factor": (
        "motherboard form factor",
        "baseboard form factor",
    ),
    "case_supported_form_factor": (
        "case supported form factor",
        "supported motherboard form factor",
        "case form factor support",
    ),
}
_COMPATIBILITY_ATTRIBUTES = {
    "cpu_socket": "cpu.socket",
    "motherboard_socket": "motherboard.socket",
    "installed_memory_generation": "memory_type",
    "motherboard_memory_support": "motherboard.memory_support",
    "gpu_pcie_interface": "gpu.pcie_interface",
    "motherboard_pcie_support": "motherboard.pcie_support",
    "psu_capacity": "power_thermal.psu_capacity",
    "system_power_requirement": "power_thermal.system_power_requirement",
    "gpu_connector_requirement": "power_thermal.gpu_connector_requirement",
    "psu_available_connectors": "power_thermal.psu_available_connectors",
    "motherboard_form_factor": "motherboard.form_factor",
    "case_supported_form_factor": "case.supported_form_factor",
}
_COMPATIBILITY_DOMAINS = {
    "cpu_socket": "cpu",
    "motherboard_socket": "motherboard",
    "installed_memory_generation": "memory",
    "motherboard_memory_support": "motherboard",
    "gpu_pcie_interface": "gpu",
    "motherboard_pcie_support": "motherboard",
    "psu_capacity": "power_thermal",
    "system_power_requirement": "power_thermal",
    "gpu_connector_requirement": "power_thermal",
    "psu_available_connectors": "power_thermal",
    "motherboard_form_factor": "motherboard",
    "case_supported_form_factor": "case",
}
_PROPERTY_HEADERS = {"property", "attribute", "specification", "field"}
_VALUE_HEADERS = {"value", "raw value", "specification value"}
_GENERATION_PATTERN = re.compile(
    r"\b(?:ddr\d|lpddr\d?x?|gddr\dx?|hbm\d?)\b",
    re.IGNORECASE,
)
_CONNECTOR_PATTERN = re.compile(
    r"(?:(\d+)\s*[x×]\s*)?(12v[\s-]?2x6|12vhpwr|\d+\s*[- ]?\s*pin)",
    re.IGNORECASE,
)
_SOCKET_PATTERN = re.compile(
    r"\b(?:lga|am|sp|strx|str)\s*-?\s*\d+[a-z]?\b",
    re.IGNORECASE,
)


def _normalize(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value).casefold()).strip()


def _matches_alias(value: Any, aliases: tuple[str, ...]) -> str | None:
    normalized = f" {_normalize(value)} "
    return next(
        (
            alias
            for alias in aliases
            if f" {_normalize(alias)} " in normalized
        ),
        None,
    )


def _numeric(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
    else:
        match = re.match(
            r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)",
            str(value),
        )
        if not match:
            return None
        number = float(match.group(1))
    return number if math.isfinite(number) else None


def _numeric_observation(item: dict[str, Any]) -> float | None:
    if item.get("unit_compatibility") == "incompatible":
        return None
    normalized = item.get("normalized_value")
    if normalized is not None:
        return _numeric(normalized)
    if item.get("measurement_status") in {
        "ambiguous_unit",
        "conflicting_units",
        "incompatible_unit",
        "invalid_conversion",
        "unsupported_unit",
    }:
        return None
    return _numeric(item.get("raw_value"))


def _safe_unit_label(unit: str | None) -> str | None:
    try:
        return normalize_unit_label(unit)
    except ValueError:
        return None


def _json_value(value: Any) -> Any:
    if pd.api.types.is_scalar(value) and bool(pd.isna(value)):
        return None
    if hasattr(value, "item") and callable(value.item):
        return value.item()
    if hasattr(value, "isoformat") and callable(value.isoformat):
        return value.isoformat()
    return value


def _source_row_number(
    dataframe: pd.DataFrame,
    row_index: Any,
    row_position: int,
) -> int:
    if dataframe.attrs.get("source_rows_are_excel_indices"):
        try:
            return int(row_index) + 1
        except (TypeError, ValueError):
            pass
    return row_position + 2


def _timestamp_column(dataframe: pd.DataFrame) -> str | None:
    return next(
        (
            str(column)
            for column in dataframe.columns
            if _normalize(column) in _TIMESTAMP_HEADERS
        ),
        None,
    )


def _parse_timestamp(value: Any) -> str | None:
    if isinstance(value, str):
        raw = value.strip()
    elif isinstance(value, (datetime, pd.Timestamp)):
        raw = value
    else:
        return None
    if not raw:
        return None
    parsed = pd.to_datetime(raw, errors="coerce", utc=True)
    if pd.isna(parsed):
        return None
    return parsed.isoformat()


def _source_row_context(
    dataframe: pd.DataFrame,
) -> dict[int, dict[str, str | None]]:
    timestamp_column = _timestamp_column(dataframe)
    device_columns = [
        str(column)
        for column in dataframe.columns
        if _normalize(column) in _DEVICE_HEADERS
    ]
    contexts: dict[int, dict[str, str | None]] = {}
    for row_position, (row_index, row) in enumerate(dataframe.iterrows()):
        source_row = _source_row_number(dataframe, row_index, row_position)
        device = next(
            (
                str(row[column]).strip()
                for column in device_columns
                if pd.api.types.is_scalar(row[column])
                and not pd.isna(row[column])
                and str(row[column]).strip()
            ),
            None,
        )
        timestamp = (
            _parse_timestamp(row[timestamp_column])
            if timestamp_column is not None
            else None
        )
        contexts[source_row] = {
            "device": device,
            "timestamp_utc": timestamp,
        }
    return contexts


def _source_scope(
    source: dict[str, Any],
    dataframe: pd.DataFrame,
) -> str:
    host_column = next(
        (
            str(column)
            for column in dataframe.columns
            if _normalize(column) in {"host", "hostname", "system id", "asset tag"}
        ),
        None,
    )
    if host_column is not None:
        host_values = {
            str(value).strip().casefold()
            for value in dataframe[host_column]
            if pd.api.types.is_scalar(value)
            and not pd.isna(value)
            and str(value).strip()
        }
        if len(host_values) == 1:
            return f"host:{next(iter(host_values))}"
    for line in dataframe.attrs.get("document_metadata_lines", []):
        for token in str(line).lstrip("# ").split(";"):
            key, separator, value = token.partition("=")
            if (
                separator
                and _normalize(key) in {"host", "hostname", "computer", "computer name"}
                and value.strip()
            ):
                return f"host:{_normalize(value)}"
    return f"file:{source.get('source_id') or 'source'}"


def _compatibility_column_unit(
    column: str,
    row: pd.Series,
    unit_columns: list[str],
) -> str | None:
    match = re.search(r"[\[(]([^\])]+)[\])]\s*$", column)
    if match:
        return match.group(1).strip()
    for unit_column in unit_columns:
        value = row[unit_column]
        if pd.api.types.is_scalar(value) and not pd.isna(value):
            return str(value).strip() or None
    value = str(row[column])
    match = re.fullmatch(
        r"\s*[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\s+(.+?)\s*",
        value,
    )
    if match:
        return match.group(1).strip()
    return None


def _device_for_row(row: pd.Series, dataframe: pd.DataFrame) -> str | None:
    for column in dataframe.columns:
        if _normalize(column) not in _DEVICE_HEADERS:
            continue
        value = row[column]
        if pd.api.types.is_scalar(value) and not pd.isna(value):
            text = str(value).strip()
            if text:
                return text
    return None


def _extract_compatibility_observations(
    source: dict[str, Any],
) -> list[dict[str, Any]]:
    dataframe = source.get("dataframe")
    if not isinstance(dataframe, pd.DataFrame):
        return []
    scope = _source_scope(source, dataframe)
    source_id = str(source.get("source_id") or "source")
    source_sheet = source.get("source_sheet")
    unit_columns = [
        str(column)
        for column in dataframe.columns
        if _normalize(column) in {"unit", "units", "uom", "measurement unit"}
    ]
    property_column = next(
        (
            str(column)
            for column in dataframe.columns
            if _normalize(column) in _PROPERTY_HEADERS
        ),
        None,
    )
    value_column = next(
        (
            str(column)
            for column in dataframe.columns
            if _normalize(column) in _VALUE_HEADERS
        ),
        None,
    )
    observations: list[dict[str, Any]] = []
    for row_position, (row_index, row) in enumerate(dataframe.iterrows()):
        source_row = _source_row_number(dataframe, row_index, row_position)
        common = {
            "source_id": source_id,
            "source_sheet": source_sheet,
            "source_row": source_row,
            "device": _device_for_row(row, dataframe),
            "system_scope": scope,
        }
        for column in dataframe.columns:
            source_column = str(column)
            if source_column in unit_columns or source_column == value_column:
                continue
            for field, aliases in _COMPATIBILITY_FIELDS.items():
                alias = _matches_alias(source_column, aliases)
                if alias is None:
                    continue
                value = row[source_column]
                if not pd.api.types.is_scalar(value) or pd.isna(value):
                    continue
                text = str(value).strip()
                if not text:
                    continue
                observations.append({
                    **common,
                    "field": field,
                    "attribute": _COMPATIBILITY_ATTRIBUTES[field],
                    "raw_value": _json_value(value),
                    "source_column": source_column,
                    "unit_raw": _compatibility_column_unit(
                        source_column,
                        row,
                        unit_columns,
                    ),
                    "matched_alias": alias,
                })
        if (
            property_column is not None
            and value_column is not None
            and pd.api.types.is_scalar(row[property_column])
            and not pd.isna(row[property_column])
        ):
            label = str(row[property_column]).strip()
            for field, aliases in _COMPATIBILITY_FIELDS.items():
                alias = _matches_alias(label, aliases)
                value = row[value_column]
                if (
                    alias is None
                    or not pd.api.types.is_scalar(value)
                    or pd.isna(value)
                    or not str(value).strip()
                ):
                    continue
                observations.append({
                    **common,
                    "field": field,
                    "attribute": _COMPATIBILITY_ATTRIBUTES[field],
                    "raw_value": _json_value(value),
                    "source_column": value_column,
                    "source_label_column": property_column,
                    "unit_raw": _compatibility_column_unit(
                        value_column,
                        row,
                        unit_columns,
                    ),
                    "matched_alias": alias,
                })
    return observations


def _add_evidence(
    evidence: list[dict[str, Any]],
    index: dict[tuple[Any, ...], dict[str, Any]],
    item: dict[str, Any],
) -> str:
    raw_key = json.dumps(item.get("raw_value"), sort_keys=True, default=str)
    key = (
        item.get("source_id"),
        item.get("source_sheet"),
        item.get("source_row"),
        item.get("source_column"),
        item.get("attribute"),
        raw_key,
        item.get("unit_raw"),
    )
    existing = index.get(key)
    if existing is not None:
        for name in ("analyzer_ids", "domains"):
            existing[name] = sorted(
                set(existing.get(name, [])) | set(item.get(name, []))
            )
        return existing["evidence_id"]
    item["evidence_id"] = f"E{len(evidence) + 1:05d}"
    item["analyzer_ids"] = sorted(set(item.get("analyzer_ids", [])))
    item["domains"] = sorted(set(item.get("domains", [])))
    evidence.append(item)
    index[key] = item
    return item["evidence_id"]


def _collect_evidence(
    sources: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    evidence: list[dict[str, Any]] = []
    evidence_index: dict[tuple[Any, ...], dict[str, Any]] = {}
    compatibility_observations: list[dict[str, Any]] = []
    for position, source in enumerate(sources):
        dataframe = source.get("dataframe")
        if not isinstance(dataframe, pd.DataFrame):
            continue
        source_id = str(
            source.get("source_id")
            or dataframe.attrs.get("source_filename")
            or f"source_{position + 1}"
        )
        source_sheet = source.get("source_sheet")
        system_scope = _source_scope(source, dataframe)
        row_context = _source_row_context(dataframe)
        suite = source.get("specialized_hardware_analysis") or source.get(
            "analysis"
        ) or {}
        for analyzer in suite.get("analyzers", []):
            analyzer_id = str(analyzer.get("analyzer_id", "unknown"))
            for item in analyzer.get("evidence", []):
                source_row = item.get("source_row")
                context = row_context.get(source_row, {})
                attribute = item.get("attribute")
                evidence_item = {
                    "source_id": source_id,
                    "source_sheet": source_sheet,
                    "system_scope": system_scope,
                    "source_row": source_row,
                    "source_column": item.get("source_column"),
                    "source_label_column": item.get("source_label_column"),
                    "attribute": attribute,
                    "raw_value": item.get("raw_value"),
                    "normalized_value": item.get("normalized_value"),
                    "normalized_unit": item.get("normalized_unit"),
                    "conversion_applied": item.get("conversion_applied", False),
                    "unit_raw": item.get("unit_raw"),
                    "measurement_status": item.get("measurement_status"),
                    "unit_compatibility": item.get("unit_compatibility"),
                    "matched_alias": item.get("matched_alias"),
                    "device": context.get("device"),
                    "device_id": item.get("device_id"),
                    "timestamp_utc": context.get("timestamp_utc"),
                    "analyzer_ids": [analyzer_id],
                    "domains": [_domain_for_evidence(analyzer_id, attribute)],
                }
                _add_evidence(evidence, evidence_index, evidence_item)
        source_context = {**source, "source_id": source_id}
        for observation in _extract_compatibility_observations(source_context):
            source_row = observation["source_row"]
            context = row_context.get(source_row, {})
            item = {
                "source_id": source_id,
                "source_sheet": source_sheet,
                "source_row": source_row,
                "source_column": observation["source_column"],
                "source_label_column": observation.get("source_label_column"),
                "attribute": observation["attribute"],
                "raw_value": observation["raw_value"],
                "unit_raw": observation.get("unit_raw"),
                "unit_compatibility": "unknown",
                "matched_alias": observation["matched_alias"],
                "device": observation.get("device") or context.get("device"),
                "timestamp_utc": context.get("timestamp_utc"),
                "analyzer_ids": ["compatibility"],
                "domains": [
                    "compatibility",
                    _COMPATIBILITY_DOMAINS[observation["field"]],
                ],
                "system_scope": observation["system_scope"],
                "compatibility_field": observation["field"],
            }
            observation["evidence_id"] = _add_evidence(
                evidence,
                evidence_index,
                item,
            )
            compatibility_observations.append(observation)
    return evidence, compatibility_observations


def _reference_ids(items: list[dict[str, Any]]) -> list[str]:
    return sorted({
        item["evidence_id"]
        for item in items
        if item.get("evidence_id")
    })


def _attribute_items(
    evidence: list[dict[str, Any]],
    *attributes: str,
) -> list[dict[str, Any]]:
    wanted = set(attributes)
    return [item for item in evidence if item.get("attribute") in wanted]


def _domain_for_evidence(analyzer_id: str, attribute: Any) -> str:
    value = str(attribute or "").casefold()
    for domain, prefixes in {
        "cpu": ("cpu.", "cpu_"),
        "gpu": ("gpu.", "gpu_", "vram."),
        "memory": ("memory.", "memory_", "ram."),
        "storage": ("storage.", "storage_"),
        "firmware": ("firmware.", "bios.", "smbios."),
        "connectivity": ("connectivity.", "pcie.", "bus."),
    }.items():
        if value.startswith(prefixes):
            return domain
    return _ANALYZER_DOMAINS.get(analyzer_id, "hardware")


def _temporal_analysis(
    evidence: list[dict[str, Any]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    groups: dict[tuple[str, str | None, str, str | None], list[dict[str, Any]]] = {}
    timestamped = [
        item
        for item in evidence
        if item.get("timestamp_utc")
        and _numeric_observation(item) is not None
        and "compatibility" not in item.get("domains", [])
    ]
    for item in timestamped:
        unit = item.get("normalized_unit") or (
            _safe_unit_label(item["unit_raw"]) if item.get("unit_raw") else None
        )
        key = (
            str(item.get("system_scope") or f"file:{item['source_id']}"),
            item.get("device"),
            item["attribute"],
            unit,
        )
        groups.setdefault(key, []).append(item)
    series = []
    series_by_key: list[dict[str, Any]] = []
    for key, items in groups.items():
        by_timestamp: dict[str, list[dict[str, Any]]] = {}
        for item in items:
            by_timestamp.setdefault(item["timestamp_utc"], []).append(item)
        points = [
            {
                "timestamp_utc": timestamp,
                "value": _numeric_observation(group[0]),
                "evidence_ids": _reference_ids(group),
            }
            for timestamp, group in sorted(by_timestamp.items())
            if len(group) == 1
        ]
        if len(points) < 2:
            continue
        first_value = points[0]["value"]
        last_value = points[-1]["value"]
        direction = (
            "increasing"
            if last_value > first_value
            else "decreasing"
            if last_value < first_value
            else "unchanged"
        )
        series_item = {
            "system_scope": key[0],
            "device": key[1],
            "attribute": key[2],
            "domain": next(
                (
                    domain
                    for item in items
                    for domain in item.get("domains", [])
                ),
                "hardware",
            ),
            "unit": key[3],
            "sources": [
                {
                    "source_id": source_id,
                    "source_sheet": source_sheet or None,
                }
                for source_id, source_sheet in sorted({
                    (
                        item["source_id"],
                        str(item.get("source_sheet") or ""),
                    )
                    for item in items
                })
            ],
            "point_count": len(points),
            "start_timestamp_utc": points[0]["timestamp_utc"],
            "end_timestamp_utc": points[-1]["timestamp_utc"],
            "start_value": first_value,
            "end_value": last_value,
            "delta": last_value - first_value,
            "direction": direction,
            "points": points[:100],
            "truncated": len(points) > 100,
            "evidence_ids": sorted({
                evidence_id
                for point in points
                for evidence_id in point["evidence_ids"]
            }),
        }
        series.append(series_item)
        series_by_key.append({
            **series_item,
            "_point_map": {
                point["timestamp_utc"]: point["value"]
                for point in points
            },
        })
    result = {
        "status": "available" if series else "insufficient_data",
        "timestamped_observation_count": len(timestamped),
        "series_count": len(series),
        "series": series[:100],
        "truncated": len(series) > 100,
        "timestamp_policy": (
            "Only explicit per-row timestamp columns are used. Document-level "
            "collection metadata is not copied onto individual readings."
        ),
    }
    return result, series_by_key


def _correlation_analysis(
    series: list[dict[str, Any]],
) -> dict[str, Any]:
    correlations = []
    for index, first in enumerate(series):
        for second in series[index + 1:]:
            if (
                first["system_scope"] != second["system_scope"]
                or first["attribute"] == second["attribute"]
                or first["domain"] == second["domain"]
            ):
                continue
            timestamps = sorted(
                set(first["_point_map"]) & set(second["_point_map"])
            )
            if len(timestamps) < 3:
                continue
            x = [first["_point_map"][time] for time in timestamps]
            y = [second["_point_map"][time] for time in timestamps]
            mean_x = sum(x) / len(x)
            mean_y = sum(y) / len(y)
            sum_x = sum((value - mean_x) ** 2 for value in x)
            sum_y = sum((value - mean_y) ** 2 for value in y)
            if sum_x == 0 or sum_y == 0:
                continue
            coefficient = sum(
                (left - mean_x) * (right - mean_y)
                for left, right in zip(x, y)
            ) / math.sqrt(sum_x * sum_y)
            correlations.append({
                "system_scope": first["system_scope"],
                "sources": first["sources"] + second["sources"],
                "first_attribute": first["attribute"],
                "first_domain": first["domain"],
                "second_attribute": second["attribute"],
                "second_domain": second["domain"],
                "paired_point_count": len(timestamps),
                "pearson_r": round(coefficient, 6),
                "evidence_ids": sorted(
                    set(first["evidence_ids"]) | set(second["evidence_ids"])
                ),
                "interpretation": (
                    "Descriptive temporal association only; correlation "
                    "does not establish causation."
                ),
            })
    return {
        "status": "available" if correlations else "insufficient_data",
        "minimum_paired_points": 3,
        "correlation_count": len(correlations),
        "correlations": correlations[:100],
        "truncated": len(correlations) > 100,
    }


def _bottleneck_analysis(
    evidence: list[dict[str, Any]],
    series: list[dict[str, Any]],
) -> dict[str, Any]:
    hypotheses = []
    requests = []
    cpu_util = _attribute_items(evidence, "cpu.utilization")
    gpu_util = _attribute_items(evidence, "gpu.utilization")
    memory_util = _attribute_items(evidence, "memory.usage")
    fps = _attribute_items(evidence, "gpu.frames_per_second")
    def percentage_snapshots(
        items: list[dict[str, Any]],
        predicate: Callable[[float], bool],
    ) -> list[dict[str, Any]]:
        matched = []
        for item in items:
            number = _numeric_observation(item)
            if (
                item.get("unit_raw")
                and _safe_unit_label(item["unit_raw"]) == "%"
                and number is not None
                and predicate(number)
            ):
                matched.append(item)
        return matched

    cpu_snapshots = percentage_snapshots(cpu_util, lambda value: value >= 90)
    gpu_snapshots = percentage_snapshots(gpu_util, lambda value: value <= 70)
    memory_snapshots = percentage_snapshots(
        memory_util,
        lambda value: value >= 85,
    )

    def series_by_attribute(attribute: str) -> list[dict[str, Any]]:
        return [item for item in series if item["attribute"] == attribute]

    cpu_series = series_by_attribute("cpu.utilization")
    gpu_series = series_by_attribute("gpu.utilization")
    fps_series = series_by_attribute("gpu.frames_per_second")
    aligned_candidate = None
    for cpu in cpu_series:
        for gpu in gpu_series:
            for frame_rate in fps_series:
                if not (
                    cpu["system_scope"] == gpu["system_scope"]
                    == frame_rate["system_scope"]
                    and cpu["unit"] == "%"
                    and gpu["unit"] == "%"
                ):
                    continue
                timestamps = sorted(
                    set(cpu["_point_map"])
                    & set(gpu["_point_map"])
                    & set(frame_rate["_point_map"])
                )
                if len(timestamps) < 3:
                    continue
                cpu_values = [cpu["_point_map"][time] for time in timestamps]
                gpu_values = [gpu["_point_map"][time] for time in timestamps]
                fps_values = [
                    frame_rate["_point_map"][time] for time in timestamps
                ]
                if (
                    sum(cpu_values) / len(cpu_values) >= 90
                    and sum(gpu_values) / len(gpu_values) <= 70
                    and fps_values[-1] < fps_values[0]
                ):
                    aligned_candidate = {
                        "id": "cpu_gpu_workload_imbalance_candidate",
                        "assessment": "temporal_candidate",
                        "message": (
                            "Aligned samples show high CPU utilization, lower "
                            "GPU utilization, and declining FPS; this is a "
                            "bottleneck hypothesis, not a confirmed diagnosis."
                        ),
                        "evidence_ids": sorted(
                            set(cpu["evidence_ids"])
                            | set(gpu["evidence_ids"])
                            | set(frame_rate["evidence_ids"])
                        ),
                        "aligned_point_count": len(timestamps),
                    }
                    break
            if aligned_candidate:
                break
        if aligned_candidate:
            break
    if aligned_candidate:
        hypotheses.append(aligned_candidate)
    else:
        snapshot_evidence = cpu_snapshots + gpu_snapshots
        if cpu_snapshots and gpu_snapshots:
            hypotheses.append({
                "id": "cpu_gpu_workload_imbalance_candidate",
                "assessment": "snapshot_only",
                "message": (
                    "High CPU and lower GPU utilization can indicate possible "
                    "CPU-side pressure, but a single snapshot cannot establish "
                    "a bottleneck."
                ),
                "evidence_ids": _reference_ids(snapshot_evidence),
            })
        requests.extend([
            "Collect aligned CPU utilization, GPU utilization, and FPS samples over time.",
            "Include workload/game, resolution, frame-time or FPS history, and per-core CPU utilization.",
        ])
    if memory_snapshots:
        hypotheses.append({
            "id": "memory_pressure_candidate",
            "assessment": "snapshot_only",
            "message": (
                "Memory utilization is high in the supplied sample; paging, "
                "working-set pressure, and time alignment are needed before "
                "linking it to a performance bottleneck."
            ),
            "evidence_ids": _reference_ids(memory_snapshots),
        })
        requests.append(
            "Provide memory commitment, available memory, and paging activity over the same time interval."
        )
    if not fps:
        requests.append("Provide timestamped FPS or frame-time measurements.")
    return {
        "status": "available" if aligned_candidate else "insufficient_data",
        "conclusion": (
            "candidate_requires_validation"
            if aligned_candidate
            else "not_established"
        ),
        "hypotheses": hypotheses,
        "requested_evidence": list(dict.fromkeys(requests)),
        "single_snapshot_policy": (
            "Snapshot indicators are labeled as hypotheses and never treated "
            "as a confirmed bottleneck."
        ),
    }


def _root_cause_analysis(
    evidence: list[dict[str, Any]],
    series: list[dict[str, Any]],
) -> dict[str, Any]:
    hypotheses = []
    throttling = [
        item
        for item in evidence
        if item["attribute"] == "power_thermal.thermal_throttling"
        and str(item["raw_value"]).strip().casefold()
        in {"true", "yes", "on", "1", "active", "throttling", "throttled"}
    ]
    if throttling:
        hypotheses.append({
            "id": "reported_thermal_throttling",
            "assessment": "source_reported",
            "message": (
                "The source explicitly reports thermal throttling; its cause "
                "is not inferred from that flag alone."
            ),
            "evidence_ids": _reference_ids(throttling),
        })
    hot = [
        item
        for item in evidence
        if item["attribute"] in {
            "cpu_temperature",
            "cpu.package_temperature",
            "gpu_temperature",
            "power_thermal.temperature",
        }
        and item.get("unit_raw")
        and (
            item.get("normalized_unit")
            or _safe_unit_label(item["unit_raw"])
        ) == "Cel"
        and (_numeric_observation(item) or 0) >= 85
    ]
    if hot and not throttling:
        hypotheses.append({
            "id": "thermal_stress_candidate",
            "assessment": "snapshot_only",
            "message": (
                "A temperature sample is high relative to a generic screening "
                "threshold; this alone does not establish throttling or cause."
            ),
            "evidence_ids": _reference_ids(hot),
        })
    rising_temperature = [
        item
        for item in series
        if item["attribute"] in {
            "cpu_temperature",
            "cpu.package_temperature",
            "gpu_temperature",
            "power_thermal.temperature",
        }
        and item["direction"] == "increasing"
        and item["unit"] == "Cel"
    ]
    falling_clock = [
        item
        for item in series
        if item["attribute"] in {
            "cpu.current_frequency",
            "gpu.clock",
        }
        and item["direction"] == "decreasing"
    ]
    for temperature in rising_temperature:
        for clock in falling_clock:
            if (
                temperature["system_scope"] == clock["system_scope"]
                and (
                    (
                        temperature["attribute"] in {
                            "cpu_temperature",
                            "cpu.package_temperature",
                        }
                        and clock["attribute"] == "cpu.current_frequency"
                    )
                    or (
                        temperature["attribute"] == "gpu_temperature"
                        and clock["attribute"] == "gpu.clock"
                    )
                    or (
                        temperature["attribute"]
                        == "power_thermal.temperature"
                        and temperature.get("device")
                        and temperature.get("device") == clock.get("device")
                    )
                )
            ):
                hypotheses.append({
                    "id": "temperature_rise_with_clock_decline",
                    "assessment": "temporal_candidate",
                    "message": (
                        "Temperature rises while a clock metric falls over the "
                        "same source; this association requires workload and "
                        "throttling-state validation."
                    ),
                    "evidence_ids": sorted(
                        set(temperature["evidence_ids"])
                        | set(clock["evidence_ids"])
                    ),
                })
                break
    requested = []
    if not throttling and not rising_temperature:
        requested.append(
            "Collect timestamped temperatures, clocks, package power, fan/pump RPM, and explicit throttling flags."
        )
    if hot:
        requested.append(
            "Provide device-specific thermal limits and ambient temperature before assessing thermal margin."
        )
    return {
        "status": "available" if hypotheses else "insufficient_data",
        "hypotheses": hypotheses,
        "requested_evidence": requested,
        "causality_policy": (
            "Observed symptoms and temporal associations are not root-cause "
            "proof; no causal claim is made without corroborating evidence."
        ),
    }


def _generation_tokens(value: Any) -> set[str]:
    return {
        match.group(0).casefold()
        for match in _GENERATION_PATTERN.finditer(str(value))
    }


def _connector_counts(value: Any) -> Counter[str]:
    counts: Counter[str] = Counter()
    for match in _CONNECTOR_PATTERN.finditer(str(value)):
        token = re.sub(r"[^a-z0-9]", "", match.group(2).casefold())
        counts[token] += int(match.group(1) or "1")
    return counts


def _canonical_socket(value: Any) -> str:
    return {
        re.sub(r"[^a-z0-9]", "", match.group(0).casefold())
        for match in _SOCKET_PATTERN.finditer(str(value))
    }


def _observations_for_scope(
    observations: list[dict[str, Any]],
    scope: str,
    field: str,
) -> list[dict[str, Any]]:
    return [
        item
        for item in observations
        if item["system_scope"] == scope and item["field"] == field
    ]


def _compatibility_analysis(
    observations: list[dict[str, Any]],
) -> dict[str, Any]:
    scopes = sorted({item["system_scope"] for item in observations})
    checks = []

    def add_check(
        check_id: str,
        scope: str,
        first_field: str,
        second_field: str,
        status: str,
        first: list[dict[str, Any]],
        second: list[dict[str, Any]],
        explanation: str,
    ) -> None:
        checks.append({
            "id": check_id,
            "system_scope": scope,
            "status": status,
            "values": {
                first_field: [item["raw_value"] for item in first],
                second_field: [item["raw_value"] for item in second],
            },
            "evidence_ids": _reference_ids(first + second),
            "basis": explanation,
        })

    for scope in scopes:
        cpu_socket = _observations_for_scope(
            observations, scope, "cpu_socket"
        )
        board_socket = _observations_for_scope(
            observations, scope, "motherboard_socket"
        )
        for cpu in cpu_socket:
            for board in board_socket:
                cpu_tokens = _canonical_socket(cpu["raw_value"])
                board_tokens = _canonical_socket(board["raw_value"])
                if not cpu_tokens or not board_tokens:
                    continue
                matched = bool(cpu_tokens & board_tokens)
                add_check(
                    "cpu_motherboard_socket",
                    scope,
                    "cpu_socket",
                    "motherboard_socket",
                    "compatible" if matched else "incompatible",
                    [cpu],
                    [board],
                    "Explicit socket identifiers are compared after punctuation/spacing normalization.",
                )
        installed_memory = _observations_for_scope(
            observations, scope, "installed_memory_generation"
        )
        supported_memory = _observations_for_scope(
            observations, scope, "motherboard_memory_support"
        )
        for installed in installed_memory:
            installed_tokens = _generation_tokens(installed["raw_value"])
            for supported in supported_memory:
                supported_tokens = _generation_tokens(supported["raw_value"])
                if not installed_tokens or not supported_tokens:
                    continue
                compatible = bool(installed_tokens & supported_tokens)
                add_check(
                    "memory_generation_support",
                    scope,
                    "installed_memory_generation",
                    "motherboard_memory_support",
                    "compatible" if compatible else "incompatible",
                    [installed],
                    [supported],
                    "Explicit memory generations are compared; timings, capacity, and CPU memory-controller limits are not inferred.",
                )
        gpu_interfaces = _observations_for_scope(
            observations, scope, "gpu_pcie_interface"
        )
        board_interfaces = _observations_for_scope(
            observations, scope, "motherboard_pcie_support"
        )
        for gpu in gpu_interfaces:
            for board in board_interfaces:
                same = _normalize(gpu["raw_value"]) == _normalize(
                    board["raw_value"]
                )
                add_check(
                    "gpu_motherboard_pcie_interface",
                    scope,
                    "gpu_pcie_interface",
                    "motherboard_pcie_support",
                    "compatible" if same else "needs_review",
                    [gpu],
                    [board],
                    "Exact interface text can be matched; differing PCIe generations are not declared incompatible because link negotiation and backward compatibility need platform detail.",
                )
        psu_capacity = _observations_for_scope(
            observations, scope, "psu_capacity"
        )
        power_requirement = _observations_for_scope(
            observations, scope, "system_power_requirement"
        )
        for capacity in psu_capacity:
            for requirement in power_requirement:
                capacity_unit = (
                    capacity.get("normalized_unit")
                    or capacity.get("unit_raw")
                )
                requirement_unit = (
                    requirement.get("normalized_unit")
                    or requirement.get("unit_raw")
                )
                if not capacity_unit or not requirement_unit:
                    continue
                normalized_capacity = _safe_unit_label(capacity_unit)
                normalized_requirement = _safe_unit_label(requirement_unit)
                if (
                    normalized_capacity != normalized_requirement
                    or _UNIT_DIMENSIONS.get(
                        normalized_capacity.casefold()
                    ) != "power"
                ):
                    continue
                capacity_value = _numeric_observation(capacity)
                requirement_value = _numeric_observation(requirement)
                if capacity_value is None or requirement_value is None:
                    continue
                sufficient = capacity_value >= requirement_value
                add_check(
                    "psu_declared_system_power",
                    scope,
                    "psu_capacity",
                    "system_power_requirement",
                    "compatible" if sufficient else "incompatible",
                    [capacity],
                    [requirement],
                    "Only explicit PSU capacity and total-system requirement in the same reported unit are compared; no headroom is assumed.",
                )
        required_connectors = _observations_for_scope(
            observations, scope, "gpu_connector_requirement"
        )
        available_connectors = _observations_for_scope(
            observations, scope, "psu_available_connectors"
        )
        for required in required_connectors:
            required_tokens = _connector_counts(required["raw_value"])
            for available in available_connectors:
                available_tokens = _connector_counts(available["raw_value"])
                if not required_tokens or not available_tokens:
                    continue
                compatible = all(
                    available_tokens[token] >= count
                    for token, count in required_tokens.items()
                )
                add_check(
                    "gpu_psu_connector",
                    scope,
                    "gpu_connector_requirement",
                    "psu_available_connectors",
                    "compatible" if compatible else "incompatible",
                    [required],
                    [available],
                    "Connector names explicitly listed as required are checked against connectors explicitly listed as available.",
                )
        motherboard_form = _observations_for_scope(
            observations, scope, "motherboard_form_factor"
        )
        case_support = _observations_for_scope(
            observations, scope, "case_supported_form_factor"
        )
        for board in motherboard_form:
            board_token = _normalize(board["raw_value"])
            for case in case_support:
                supported_tokens = {
                    _normalize(token)
                    for token in re.split(r"[,;/|]", str(case["raw_value"]))
                    if token.strip()
                }
                if not supported_tokens:
                    continue
                compatible = board_token in supported_tokens
                add_check(
                    "motherboard_case_form_factor",
                    scope,
                    "motherboard_form_factor",
                    "case_supported_form_factor",
                    "compatible" if compatible else "incompatible",
                    [board],
                    [case],
                    "An explicitly stated motherboard form factor is checked against the case's explicit supported-form-factor list.",
                )
    assessed = [
        item for item in checks
        if item["status"] in {"compatible", "incompatible", "needs_review"}
    ]
    requested = [
        "Provide paired CPU and motherboard socket specifications.",
        "Provide installed memory generation and motherboard-supported memory generations.",
        "Provide GPU and motherboard PCIe interface details; exact slot/electrical compatibility may need board documentation.",
        "Provide PSU rated capacity, total system power requirement, and explicit GPU/PSU connector lists.",
        "Provide motherboard and case form-factor specifications.",
    ]
    return {
        "status": "available" if assessed else "insufficient_data",
        "checks": checks,
        "assessed_check_count": len(assessed),
        "requested_specifications": requested if not assessed else [],
        "policy": (
            "Only explicit paired specifications are compared. Missing support "
            "matrices, headroom rules, physical clearances, and manufacturer "
            "compatibility lists are not guessed."
        ),
    }


def _dependency_analysis(
    sources: list[dict[str, Any]],
) -> dict[str, Any]:
    observed_edges = []
    catalog_candidates: dict[tuple[str, str, str], dict[str, Any]] = {}
    for source in sources:
        source_id = str(source.get("source_id") or "source")
        source_sheet = source.get("source_sheet")
        profile = source.get("hardware_profile") or {}
        for relationship in profile.get("semantic_relationships", []):
            evidence = relationship.get("evidence", {})
            source_row = evidence.get("source_row")
            if source.get("dataframe") is not None:
                dataframe = source["dataframe"]
                if dataframe.attrs.get("source_rows_are_excel_indices"):
                    source_row = int(source_row) - 1 if source_row else None
            observed_edges.append({
                "from": relationship.get("from"),
                "relation": relationship.get("relation"),
                "to": relationship.get("to"),
                "status": "observed",
                "source_id": source_id,
                "source_sheet": source_sheet,
                "source_row": source_row,
                "evidence_columns": evidence.get("columns", []),
                "confidence": relationship.get("confidence"),
            })
        taxonomy = profile.get("taxonomy", {})
        for candidate in taxonomy.get("relationship_candidates", []):
            key = (
                str(candidate.get("from")),
                str(candidate.get("relation")),
                str(candidate.get("to")),
            )
            catalog_candidates[key] = {
                **candidate,
                "status": "not_observed",
                "observed": False,
            }
    return {
        "status": "available" if observed_edges else "insufficient_data",
        "observed_edges": observed_edges,
        "catalog_candidates": list(catalog_candidates.values()),
        "policy": (
            "Catalog relationships remain candidates. Only explicit "
            "sensor/device or source-field links are reported as observed."
        ),
    }


def _cross_file_analysis(
    evidence: list[dict[str, Any]],
    sources: list[dict[str, Any]],
) -> dict[str, Any]:
    labels: dict[str, dict[tuple[str, str | None], list[dict[str, Any]]]] = {}
    for item in evidence:
        device = item.get("device")
        if not device:
            continue
        normalized = _normalize(device)
        ref = (item["source_id"], item.get("source_sheet"))
        labels.setdefault(normalized, {}).setdefault(ref, []).append(item)
    links = []
    for label, grouped in labels.items():
        if len(grouped) < 2:
            continue
        grouped_items = [
            item for values in grouped.values() for item in values
        ]
        links.append({
            "matched_device_label": label,
            "source_count": len(grouped),
            "sources": [
                {"source_id": ref[0], "source_sheet": ref[1]}
                for ref in sorted(grouped, key=lambda value: value[0] or "")
            ],
            "evidence_ids": _reference_ids(grouped_items),
            "match_basis": "normalized explicit device label only",
            "identity_verified": False,
        })
    available_sources = len({
        (
            str(source.get("source_id") or ""),
            str(source.get("source_sheet") or ""),
        )
        for source in sources
    })
    return {
        "status": "available" if links else "insufficient_data",
        "input_source_count": available_sources,
        "matched_device_count": len(links),
        "links": links,
        "requested_inputs": (
            []
            if links
            else [
                "Provide multiple related files or worksheets with explicit shared host, asset, or device identifiers."
            ]
        ),
        "identity_policy": (
            "Matching labels join evidence for review; they do not prove that "
            "two source records describe the same physical asset."
        ),
    }


def _collect_analyzer_findings(
    sources: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    findings = []
    for source_index, source in enumerate(sources):
        source_id = str(source.get("source_id") or f"source_{source_index + 1}")
        source_sheet = source.get("source_sheet")
        suite = source.get("specialized_hardware_analysis") or source.get(
            "analysis"
        ) or {}
        for analyzer in suite.get("analyzers", []):
            analyzer_id = str(analyzer.get("analyzer_id", "unknown"))
            for finding in analyzer.get("findings", []):
                nested_evidence = finding.get("evidence", [])
                if isinstance(nested_evidence, dict):
                    nested_evidence = [nested_evidence]
                matching_evidence = []
                for candidate in evidence:
                    if (
                        candidate.get("source_id") != source_id
                        or candidate.get("source_sheet") != source_sheet
                    ):
                        continue
                    evidence_items = nested_evidence or [finding]
                    for item in evidence_items:
                        if not isinstance(item, dict):
                            continue
                        comparisons = (
                            ("source_row", "source_row"),
                            ("source_column", "source_column"),
                            ("attribute", "attribute"),
                            ("raw_value", "raw_value"),
                        )
                        supplied = [
                            (finding_key, evidence_key)
                            for finding_key, evidence_key in comparisons
                            if item.get(finding_key) is not None
                        ]
                        if supplied and all(
                            _normalize(str(item[finding_key]))
                            == _normalize(str(candidate.get(evidence_key)))
                            for finding_key, evidence_key in supplied
                        ):
                            matching_evidence.append(candidate)
                            break
                references = _reference_ids(matching_evidence)
                if not references:
                    continue
                primary = [
                    item
                    for item in matching_evidence
                    if item["evidence_id"] in references
                ]
                device = str(
                    finding.get("device_id")
                    or next(
                        (
                            item.get("device_id") or item.get("device")
                            for item in primary
                            if item.get("device_id") or item.get("device")
                        ),
                        "",
                    )
                ).strip()
                scope = next(
                    (
                        item.get("system_scope")
                        for item in primary
                        if item.get("system_scope")
                    ),
                    None,
                )
                related = [
                    item
                    for item in evidence
                    if device
                    and scope
                    and item.get("system_scope") == scope
                    and (item.get("device_id") or item.get("device"))
                    and _normalize(str(
                        item.get("device_id") or item.get("device")
                    )) == _normalize(device)
                    and not set(item.get("domains", [])).intersection(
                        domain
                        for primary_item in primary
                        for domain in primary_item.get("domains", [])
                    )
                ]
                findings.append({
                    "finding_id": str(
                        finding.get("id")
                        or finding.get("type")
                        or "analyzer_finding"
                    ),
                    "source_module": analyzer_id,
                    "severity": str(finding.get("severity") or "review").casefold(),
                    "message": str(
                        finding.get("message")
                        or finding.get("type")
                        or "Analyzer finding requires review."
                    ),
                    "status": str(
                        finding.get("status") or "requires_review"
                    ),
                    "device": device or None,
                    "system_scope": scope,
                    "evidence_ids": references,
                    "related_evidence_ids": _reference_ids(related),
                    "related_evidence_basis": (
                        "same explicit device identifier/label and system scope; "
                        "association only, not causal evidence"
                    ),
                })
    return findings


def _cross_domain_reasoning(
    evidence: list[dict[str, Any]],
    modules: dict[str, Any],
    analyzer_findings: list[dict[str, Any]],
) -> dict[str, Any]:
    evidence_ids = {item["evidence_id"] for item in evidence}
    findings = []
    recommendations = []
    priority = {"high": 0, "medium": 1, "low": 2}

    for check in modules.get("compatibility", {}).get("checks", []):
        references = sorted(
            set(check.get("evidence_ids", [])) & evidence_ids
        )
        if not references:
            continue
        state = check.get("status")
        if state not in {"incompatible", "needs_review"}:
            continue
        severity = "high" if state == "incompatible" else "medium"
        finding = {
            "finding_id": check.get("id"),
            "finding_type": "declared_specification_comparison",
            "status": state,
            "severity": severity,
            "priority_rank": priority[severity],
            "system_scope": check.get("system_scope"),
            "evidence_ids": references,
            "interpretation": check.get("basis"),
        }
        findings.append(finding)
        check_label = str(check.get("id") or "hardware specifications").replace(
            "_",
            " ",
        )
        recommendations.append({
            "title": f"Review {check_label}",
            "severity": severity,
            "reason": (
                "The explicitly supplied specifications do not match."
                if state == "incompatible"
                else "The specifications need a source-document or platform review."
            ),
            "evidence_ids": references,
            "recommended_actions": [
                "Verify the paired values against the device and platform documentation.",
                "Confirm the installed configuration before taking corrective action.",
            ],
            "confidence": {
                "status": "limited_evidence",
                "score": None,
            },
            "causal_claim": False,
        })

    severity_rank = {
        "critical": ("high", 0),
        "error": ("high", 0),
        "warning": ("high", 0),
        "high": ("high", 0),
        "review": ("medium", 1),
        "medium": ("medium", 1),
        "info": ("low", 2),
        "low": ("low", 2),
    }
    for analyzer_finding in analyzer_findings:
        severity, rank = severity_rank.get(
            analyzer_finding["severity"],
            ("medium", 1),
        )
        references = sorted({
            *analyzer_finding["evidence_ids"],
            *analyzer_finding["related_evidence_ids"],
        } & evidence_ids)
        if not references:
            continue
        finding = {
            "finding_id": analyzer_finding["finding_id"],
            "finding_type": "specialized_analyzer_finding",
            "source_module": analyzer_finding["source_module"],
            "status": analyzer_finding["status"],
            "severity": severity,
            "priority_rank": rank,
            "system_scope": analyzer_finding["system_scope"],
            "evidence_ids": references,
            "primary_evidence_ids": analyzer_finding["evidence_ids"],
            "related_evidence_ids": analyzer_finding[
                "related_evidence_ids"
            ],
            "related_evidence_basis": analyzer_finding[
                "related_evidence_basis"
            ],
            "interpretation": analyzer_finding["message"],
        }
        findings.append(finding)
        recommendations.append({
            "title": f"Review {analyzer_finding['finding_id'].replace('_', ' ')}",
            "severity": severity,
            "reason": analyzer_finding["message"],
            "evidence_ids": references,
            "recommended_actions": [
                "Verify the reported state against the original source and device.",
                "Collect relevant measurements or manufacturer guidance before corrective action.",
            ],
            "confidence": {
                "status": "limited_evidence",
                "score": None,
            },
            "causal_claim": False,
        })

    specific_temperature_rows = {
        (
            item.get("source_id"),
            item.get("source_sheet"),
            item.get("source_row"),
            item.get("source_column"),
        )
        for item in evidence
        if item.get("source_row") is not None
        and item.get("attribute") in {
            "cpu_temperature",
            "cpu.package_temperature",
            "gpu_temperature",
            "gpu.hotspot_temperature",
            "memory_temperature",
            "storage_temperature",
            "vram_temperature",
            "vrm_temperature",
            "ambient_temperature",
        }
    }
    conflicts: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for item in evidence:
        scope = item.get("system_scope")
        attribute = item.get("attribute")
        source_row_key = (
            item.get("source_id"),
            item.get("source_sheet"),
            item.get("source_row"),
            item.get("source_column"),
        )
        if (
            attribute == "power_thermal.temperature"
            and source_row_key in specific_temperature_rows
        ):
            continue
        if scope and attribute and not item.get("timestamp_utc"):
            conflicts[(str(scope), str(attribute))].append(item)
    contradictions = []
    for (scope, attribute), items in conflicts.items():
        values: dict[str, list[str]] = defaultdict(list)
        for item in items:
            value = item.get("normalized_value")
            if value is None:
                value = item.get("raw_value")
            normalized = _normalize(str(value))
            if normalized:
                values[normalized].append(item["evidence_id"])
        if len(values) < 2:
            continue
        contradiction = {
            "system_scope": scope,
            "attribute": attribute,
            "values": [
                {
                    "normalized_value": value,
                    "evidence_ids": sorted(set(references)),
                }
                for value, references in sorted(values.items())
            ],
            "status": "conflicting_source_values",
            "severity": "medium",
        }
        contradictions.append(contradiction)
        references = sorted({
            reference
            for value in contradiction["values"]
            for reference in value["evidence_ids"]
        })
        findings.append({
            "finding_id": f"source_conflict:{attribute}",
            "finding_type": "conflicting_source_values",
            "status": "requires_review",
            "severity": "medium",
            "priority_rank": priority["medium"],
            "system_scope": scope,
            "evidence_ids": references,
            "interpretation": (
                "Static source values disagree; resolve provenance or capture "
                "a fresh inventory before making a configuration claim."
            ),
        })
        recommendations.append({
            "title": f"Resolve conflicting source values for {attribute}",
            "severity": "medium",
            "reason": "Static sources report more than one value for this attribute.",
            "evidence_ids": references,
            "recommended_actions": [
                "Review each source record and its collection time.",
                "Confirm the current value on the physical device or authoritative inventory.",
            ],
            "confidence": {
                "status": "limited_evidence",
                "score": None,
            },
            "causal_claim": False,
        })

    hypotheses = []
    for module_name in ("bottleneck", "root_cause"):
        module = modules.get(module_name, {})
        for item in module.get("hypotheses", []):
            references = sorted(
                set(item.get("evidence_ids", [])) & evidence_ids
            )
            if not references:
                continue
            hypotheses.append({
                "source_module": module_name,
                "hypothesis_id": item.get("id"),
                "assessment": item.get("assessment", "unverified"),
                "status": "hypothesis_requires_validation",
                "evidence_ids": references,
                "causality_claimed": False,
            })

    findings.sort(key=lambda item: (
        item["priority_rank"],
        item["finding_id"] or "",
    ))
    recommendations.sort(key=lambda item: (
        priority[item["severity"]],
        item["title"],
    ))
    result = {
        "status": (
            "available"
            if findings or contradictions or hypotheses
            else "insufficient_data"
        ),
        "findings": findings,
        "contradictions": contradictions,
        "hypotheses": hypotheses,
        "recommendations": recommendations,
        "evidence_reference_count": len({
            reference
            for item in [*findings, *hypotheses]
            for reference in item["evidence_ids"]
        }),
        "engine_policy": {
            "deterministic_aggregation": True,
            "correlation_is_causation": False,
            "thresholds_require_governed_source": True,
            "ai_may_not_invent_thresholds_or_fault_causes": True,
            "recommendations_are": "evidence_bound_review_actions",
        },
    }
    validation = validate_instance_against_schema(result, _REASONING_SCHEMA)
    if not validation["valid"]:
        raise ValueError(
            "Cross-domain reasoning output failed schema validation: "
            f"{validation['errors']}"
        )
    return result


def _observed_domains(evidence: list[dict[str, Any]]) -> list[str]:
    return sorted({
        domain
        for item in evidence
        for domain in item.get("domains", [])
        if domain not in {"compatibility", "performance"}
        or item.get("attribute", "").startswith("gpu.")
    })


def analyze_cross_domain_hardware(
    sources: list[dict[str, Any]],
) -> dict[str, Any]:
    """Analyze related hardware evidence without inferring absent measurements."""
    evidence, compatibility_observations = _collect_evidence(sources)
    temporal, temporal_series = _temporal_analysis(evidence)
    modules = {
        "bottleneck": _bottleneck_analysis(evidence, temporal_series),
        "compatibility": _compatibility_analysis(
            compatibility_observations
        ),
        "root_cause": _root_cause_analysis(evidence, temporal_series),
        "correlation": _correlation_analysis(temporal_series),
        "dependency": _dependency_analysis(sources),
        "cross_file": _cross_file_analysis(evidence, sources),
        "temporal": temporal,
    }
    modules["knowledge_graph"] = build_hardware_knowledge_graph(
        sources,
        compatibility_checks=modules["compatibility"].get("checks", []),
        source_evidence=evidence,
    )
    analyzer_findings = _collect_analyzer_findings(sources, evidence)
    modules["reasoning"] = _cross_domain_reasoning(
        evidence,
        modules,
        analyzer_findings,
    )
    domains = _observed_domains(evidence)
    result = {
        "schema_version": "1.1.0",
        "output_schema_id": _OUTPUT_SCHEMA["$id"],
        "status": (
            "available"
            if len(domains) >= 2
            else "insufficient_data"
        ),
        "observed_domain_count": len(domains),
        "observed_domains": domains,
        "source_count": len(sources),
        "evidence_count": len(evidence),
        "evidence": evidence,
        "modules": modules,
        "limitations": [
            "Cross-domain findings are evidence-linked hypotheses, not causal proof or manufacturer compatibility certification.",
            "Temporal and correlation analysis use explicit per-row timestamps only; document-level collection timestamps are not expanded to samples.",
            "No unit conversion, benchmark normalization, missing-value imputation, or external compatibility database is applied.",
            "Knowledge graph candidates are not confirmed physical connections; only explicit source relationships are observed edges.",
        ],
    }
    validation = validate_instance_against_schema(result, _OUTPUT_SCHEMA)
    if not validation["valid"]:
        raise ValueError(
            "Cross-domain hardware intelligence output failed its schema."
        )
    return result


def has_cross_domain_hardware_signals(
    dataframe: pd.DataFrame,
    hardware_profile: dict[str, Any] | None = None,
) -> bool:
    profile = hardware_profile or {}
    if (
        profile.get("hardware_categories")
        or profile.get("taxonomy", {}).get("detected_components")
    ):
        return True
    for column in dataframe.columns:
        if any(
            _matches_alias(column, aliases)
            for aliases in _COMPATIBILITY_FIELDS.values()
        ):
            return True
    property_column = next(
        (
            str(column)
            for column in dataframe.columns
            if _normalize(column) in _PROPERTY_HEADERS
        ),
        None,
    )
    if property_column is not None:
        return any(
            any(
                _matches_alias(value, aliases)
                for aliases in _COMPATIBILITY_FIELDS.values()
            )
            for value in dataframe[property_column]
            if pd.api.types.is_scalar(value) and not pd.isna(value)
        )
    return False
