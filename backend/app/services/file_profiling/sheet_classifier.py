from __future__ import annotations

from typing import Any

import pandas as pd

from app.services.file_profiling.entity_detector import detect_entities
from app.services.file_profiling.semantic_mapper import map_sheet_columns
from app.services.file_profiling.temporal_detector import detect_temporal
from app.services.file_profiling.unit_detector import detect_units
from app.services.hardware_knowledge_base import profile_hardware_dataframe


def _normalized_headers(table: dict[str, Any]) -> set[str]:
    return {
        str(column.get("name", "")).casefold().replace("-", "_").replace(" ", "_")
        for column in table.get("columns", [])
    }


def _classify_sheet(
    sheet_name: str,
    headers: set[str],
    hardware_profile: dict[str, Any],
) -> tuple[list[str], list[str], list[str]]:
    normalized_name = sheet_name.casefold().replace("-", "_").replace(" ", "_")
    if normalized_name in {"readme", "about", "instructions"}:
        return ["documentation"], ["documentation"], ["document"]
    if normalized_name in {
        "expected_detection",
        "test_metadata",
        "expected_results",
    } or {"test_id", "test_objective", "expected_result"} & headers:
        return ["documentation"], ["documentation"], ["document"]

    domains: set[str] = set()
    data_types: set[str] = set()
    entities: set[str] = set()
    if headers & {
        "cpu_model", "cpu_cores", "cpu_threads", "processor_model",
        "workload", "benchmark_score",
    } or "cpu" in normalized_name:
        domains.add("cpu")
        entities.add("cpu")
    if headers & {
        "gpu_model", "gpu_temperature_c", "hotspot_temperature_c",
        "gpu_clock_mhz", "gpu_utilization_percent",
    } or "gpu" in normalized_name:
        domains.add("gpu")
        entities.add("gpu")
    if headers & {
        "gpu_temperature_c", "hotspot_temperature_c",
        "temperature_c", "fan_speed", "fan_rpm",
    }:
        domains.add("thermal")
    if headers & {
        "system_ram_gb", "gpu_vram_gb", "memory_type", "memory_capacity",
    }:
        domains.add("memory")
        entities.update({"system_memory"} if "system_ram_gb" in headers else set())
        if "gpu_vram_gb" in headers:
            entities.add("gpu_memory")
    if headers & {
        "storage_model", "storage_interface", "interface",
        "power_on_hours", "life_remaining_percent", "temperature_c",
    } or "storage" in normalized_name:
        domains.add("storage")
        entities.add("storage")
    if headers & {"bios_version", "smbios_version", "firmware_version"}:
        domains.add("firmware")
        entities.add("firmware")
    if headers & {"workload", "benchmark_score"} or "benchmark" in normalized_name:
        domains.add("benchmark")
        entities.add("benchmark")
        data_types.add("benchmark")
        if "observed_at" in headers:
            data_types.add("benchmark_observations")
    if "gpu" in domains and (
        {"timestamp", "observed_at"} & headers
    ) and headers & {
        "gpu_temperature_c", "hotspot_temperature_c",
        "gpu_clock_mhz", "gpu_utilization_percent",
    }:
        domains.add("telemetry")
        entities.add("telemetry")
        data_types.update({"telemetry", "time_series"})
    if "storage" in domains and "observed_at" in headers:
        data_types.update({"health_snapshot", "snapshot"})
    if headers & {
        "production_date", "target_units", "actual_units", "defect_units",
    } or "production" in normalized_name:
        domains.add("production")
        entities.update({"plant", "production_line"})
        data_types.update({"production", "time_series"})
    if headers & {
        "inspection_id", "inspection_date", "defect_type",
        "defect_count", "severity",
    } or "quality" in normalized_name or "inspection" in normalized_name:
        domains.add("quality")
        entities.add("inspection")
        data_types.add("inspection_records")

    if hardware_profile.get("hardware_categories"):
        domains.add("hardware")
    if not domains:
        domains.add("unclassified")
    if not data_types:
        data_types.add("inventory" if "hardware" in domains else "static")
    if not entities:
        entities.update(detect_entities(hardware_profile))
    return sorted(domains), sorted(data_types), sorted(entities)


def classify_sheets(
    tables: list[dict[str, Any]],
    records_by_table: dict[int, list[dict[str, Any]]],
    sheet_names: list[str],
) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {
        sheet_name: []
        for sheet_name in sheet_names
    }
    for table in tables:
        sheet_name = table.get("source_sheet")
        if sheet_name:
            grouped.setdefault(str(sheet_name), []).append(table)

    profiles = []
    for sheet_name, sheet_tables in grouped.items():
        table_profiles = []
        domains: set[str] = set()
        data_types: set[str] = set()
        entities: set[str] = set()
        sheet_column_mapping: dict[str, str] = {}
        sheet_semantics: list[dict[str, Any]] = []
        sheet_unknown_fields: list[dict[str, Any]] = []
        hardware_categories: set[str] = set()
        recognized_sensors: list[dict[str, Any]] = []
        sheet_temporal_profiles: list[dict[str, Any]] = []
        row_count = 0
        for table in sheet_tables:
            records = records_by_table.get(int(table["table_index"]), [])
            dataframe = pd.DataFrame(records)
            hardware_profile = profile_hardware_dataframe(dataframe)
            temporal = detect_temporal([table], records)
            table_fields = map_sheet_columns(sheet_name, dataframe.columns)
            for sensor in hardware_profile.get("recognized_sensors", []):
                source_column = str(sensor.get("source_column", ""))
                normalized_source = source_column.casefold().replace("-", "_")
                if normalized_source == "power_on_hours":
                    continue
                if (
                    normalized_source == "temperature_c"
                    and "storage" in sheet_name.casefold()
                ):
                    sensor = {
                        **sensor,
                        "sensor_id": "storage_temperature",
                        "unit": "Cel",
                    }
                if (
                    normalized_source == "hotspot_temperature_c"
                    and "gpu" in sheet_name.casefold()
                ):
                    sensor = {
                        **sensor,
                        "sensor_id": "gpu_hotspot_temperature",
                        "unit": "Cel",
                    }
                if (
                    normalized_source == "gpu_clock_mhz"
                    and "gpu" in sheet_name.casefold()
                ):
                    sensor = {
                        **sensor,
                        "sensor_id": "gpu_clock",
                        "unit": "MHz",
                    }
                if (
                    normalized_source == "gpu_utilization_percent"
                    and "gpu" in sheet_name.casefold()
                ):
                    sensor = {
                        **sensor,
                        "sensor_id": "gpu_utilization",
                        "unit": "%",
                    }
                recognized_sensors.append({
                    **sensor,
                    "source_sheet": sheet_name,
                    "mapping_method": "sheet_context_and_sensor_alias",
                })
            table_mapping = {}
            hardware_categories.update(
                str(item)
                for item in hardware_profile.get("hardware_categories", [])
            )
            for item in table_fields:
                target = str(item["canonical_field"])
                if item["mapping_method"] != "unresolved":
                    table_mapping[item["source_column"]] = target
                    sheet_column_mapping[item["source_column"]] = target
                sheet_semantics.append(item)
            sheet_unknown_fields.extend(
                field
                for field in hardware_profile.get("unknown_fields", [])
                if field["source_column"] not in table_mapping
            )
            table_domains, table_data_types, table_entities = _classify_sheet(
                sheet_name,
                _normalized_headers(table),
                hardware_profile,
            )
            field_entities = {
                str(field["entity"])
                for field in table_fields
                if field["entity"] != "unknown"
            }
            if field_entities:
                table_entities = sorted(set(table_entities) | field_entities)
            if "inventory_date" in {
                str(item["canonical_field"]) for item in table_fields
            }:
                temporal = {
                    **temporal,
                    "has_timestamp": False,
                    "timestamp_columns": [],
                    "timezone_status": "not_present",
                }
            sheet_temporal_profiles.append(temporal)
            domains.update(table_domains)
            data_types.update(table_data_types)
            entities.update(table_entities)
            row_count += int(table["row_count"])
            table_profiles.append({
                "table_index": table["table_index"],
                "row_count": table["row_count"],
                "column_count": table["column_count"],
                "headers": table["headers"],
                "domains": table_domains,
                "data_types": table_data_types,
                "entities": table_entities,
                "temporal": temporal,
                "field_mappings": table_fields,
                "column_mapping": table_mapping,
                "hardware_categories": hardware_profile.get(
                    "hardware_categories",
                    [],
                ),
                "unit_profile": detect_units([table]),
                "recognized_sensors": hardware_profile.get(
                    "recognized_sensors",
                    [],
                ),
            })
        if sheet_name.casefold() in {"readme", "about", "instructions"}:
            sheet_column_mapping = {}
            sheet_semantics = []
            sheet_unknown_fields = []
        temporal_statuses = {
            item["timezone_status"]
            for item in sheet_temporal_profiles
            if item["has_timestamp"]
        }
        profiles.append({
            "source_sheet": sheet_name,
            "status": "profiled" if sheet_tables else "empty",
            "row_count": row_count,
            "table_count": len(table_profiles),
            "domains": sorted(domains),
            "data_types": sorted(data_types),
            "entities": sorted(entities),
            "field_mappings": sheet_semantics,
            "column_mapping": sheet_column_mapping,
            "unknown_fields": sheet_unknown_fields,
            "hardware_categories": sorted(hardware_categories),
            "unit_profile": [
                unit
                for table in table_profiles
                for unit in table["unit_profile"]
            ],
            "recognized_sensors": recognized_sensors,
            "temporal": {
                "has_timestamp": any(
                    item["has_timestamp"] for item in sheet_temporal_profiles
                ),
                "timestamp_columns": list(dict.fromkeys(
                    column
                    for item in sheet_temporal_profiles
                    for column in item["timestamp_columns"]
                )),
                "timezone_status": (
                    next(iter(temporal_statuses))
                    if len(temporal_statuses) == 1
                    else "mixed"
                    if temporal_statuses
                    else "not_present"
                ),
            },
            "tables": table_profiles,
        })
    return profiles
