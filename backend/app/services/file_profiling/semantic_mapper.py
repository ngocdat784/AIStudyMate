from __future__ import annotations

import re
import unicodedata
from typing import Any

from app.services.hardware_measurement_intelligence import unit_from_header


_FIELD_RULES: dict[str, tuple[str, str, str, str | None]] = {
    "device_id": ("device_id", "device", "identifier", None),
    "device_name": ("device_name", "device", "categorical", None),
    "cpu_model": ("cpu_model", "cpu", "categorical", None),
    "cpu_cores": ("cpu_core_count", "cpu", "measurement", None),
    "cpu_threads": ("cpu_threads", "cpu", "measurement", None),
    "gpu_model": ("gpu_model", "gpu", "categorical", None),
    "gpu_vram_gb": ("gpu_vram", "gpu_memory", "measurement", "GB"),
    "system_ram_gb": ("system_memory", "memory", "measurement", "GB"),
    "memory_type": ("memory_type", "memory", "categorical", None),
    "storage_model": ("storage_model", "storage", "categorical", None),
    "storage_interface": ("storage_interface", "storage", "categorical", None),
    "interface": ("storage_interface", "storage", "categorical", None),
    "bios_version": ("bios_version", "firmware", "version", None),
    "smbios_version": ("smbios_version", "firmware", "version", None),
    "benchmark_id": ("benchmark_id", "benchmark", "identifier", None),
    "benchmark_score": ("benchmark_score", "benchmark", "measurement", None),
    "score_unit": ("benchmark_score_unit", "benchmark", "categorical", None),
    "benchmark_version": ("benchmark_version", "benchmark", "version", None),
    "workload": ("benchmark_workload", "benchmark", "categorical", None),
    "inventory_date": ("inventory_date", "device", "datetime", None),
    "timestamp": ("observed_at", "telemetry", "datetime", None),
    "observed_at": ("observed_at", "telemetry", "datetime", None),
    "event_timestamp": ("observed_at", "telemetry", "datetime", None),
    "event_id": ("event_id", "event", "identifier", None),
    "event_type": ("event_type", "event", "categorical", None),
    "metric_value": ("sensor_value", "telemetry", "measurement", None),
    "metric_unit": ("sensor.reading_unit", "telemetry", "categorical", None),
    "metric_name": ("telemetry.metric_name", "telemetry", "categorical", None),
    "severity": ("event_severity", "event", "categorical", None),
    "telemetry_id": ("telemetry_id", "telemetry", "identifier", None),
    "storage_record_id": ("storage_record_id", "storage", "identifier", None),
    "life_remaining_percent": (
        "storage.life_remaining_percent",
        "storage",
        "measurement",
        "%",
    ),
    "power_on_hours": ("storage.power_on_hours", "storage", "measurement", "h"),
    "production_date": ("production_date", "production", "datetime", None),
    "target_units": ("production_target", "production", "measurement", None),
    "actual_units": ("production_count", "production", "measurement", None),
    "defect_units": ("defective_units", "quality", "measurement", None),
    "plant_id": ("plant_id", "plant", "identifier", None),
    "line_id": ("line_id", "production_line", "identifier", None),
    "inspection_id": ("inspection_id", "inspection", "identifier", None),
    "inspection_date": ("inspection_date", "quality", "datetime", None),
    "defect_type": ("defect_type", "quality", "categorical", None),
    "defect_count": ("defect_count", "quality", "measurement", None),
    "severity": ("severity", "quality", "categorical", None),
}


def _normalize_header(value: Any) -> str:
    decomposed = unicodedata.normalize("NFKD", str(value).casefold())
    ascii_text = "".join(
        char for char in decomposed
        if not unicodedata.combining(char)
    )
    return re.sub(r"[^a-z0-9]+", "_", ascii_text).strip("_")


def map_sheet_columns(
    sheet_name: str,
    columns: list[Any],
) -> list[dict[str, Any]]:
    context = _normalize_header(sheet_name)
    mappings = []
    for column in columns:
        source = str(column)
        normalized = _normalize_header(source)
        rule = _FIELD_RULES.get(normalized)
        field, entity, data_type, fallback_unit = rule or (
            normalized or source,
            "unknown",
            "unknown",
            None,
        )
        unit = unit_from_header(source) or fallback_unit
        if normalized == "temperature_c" and "storage" in context:
            field, entity, data_type, unit = (
                "storage_temperature",
                "storage",
                "measurement",
                unit or "C",
            )
        elif normalized == "hotspot_temperature_c" and "gpu" in context:
            field, entity, data_type, unit = (
                "gpu_hotspot_temperature",
                "gpu",
                "measurement",
                unit or "C",
            )
        elif normalized == "gpu_temperature_c":
            field, entity, data_type = (
                "gpu_temperature",
                "gpu",
                "measurement",
            )
            unit = unit or "C"
        elif normalized == "gpu_clock_mhz":
            field, entity, data_type, unit = (
                "gpu_clock",
                "gpu",
                "measurement",
                unit or "MHz",
            )
        elif normalized == "gpu_utilization_percent":
            field, entity, data_type, unit = (
                "gpu_utilization",
                "gpu",
                "measurement",
                unit or "%",
            )
        elif normalized == "gpu_vram_gb":
            field, entity, data_type = "gpu_vram", "gpu_memory", "measurement"
            unit = unit or "GB"
        elif normalized == "system_ram_gb":
            field, entity, data_type = "system_memory", "memory", "measurement"
            unit = unit or "GB"
        elif normalized == "benchmark_score" and "cpu" in context:
            field, entity, data_type = "cpu.spec_score", "cpu", "measurement"
        method = (
            "sheet_context_and_semantic_alias"
            if (normalized in _FIELD_RULES or unit or field != normalized)
            else "unresolved"
        )
        mappings.append({
            "source_column": source,
            "canonical_field": field,
            "entity": entity,
            "data_type": data_type,
            "unit": unit,
            "confidence": 0.99 if method != "unresolved" else 0.0,
            "mapping_method": method,
            "requires_review": method == "unresolved",
            "evidence": {
                "source_header": source,
                "normalized_header": normalized,
                "sheet_context": sheet_name,
            },
        })
    return mappings
