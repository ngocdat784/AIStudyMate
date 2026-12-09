from __future__ import annotations

import hashlib
import logging
import math
import re
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from typing import Any

import pandas as pd

from app.services.analysis_execution.execution_context import ExecutionContext
from app.services.analysis_execution.execution_graph import (
    ExecutionGraph,
    ExecutionNode,
)
from app.services.analysis_execution.execution_scheduler import ExecutionScheduler
from app.services.hardware_knowledge_base import (
    load_knowledge_json,
    normalize_unit_label,
    profile_hardware_dataframe,
)
from app.services.hardware_measurement_intelligence import (
    normalize_measurement,
    unit_from_header,
)
from app.services.telemetry_interoperability import (
    validate_instance_against_schema,
)


_OUTPUT_SCHEMA = load_knowledge_json(
    "schemas/specialized_hardware_analyzer_output_schema.json"
)
_LOGGER = logging.getLogger(__name__)
_UNIT_NORMALIZATION = load_knowledge_json(
    "dictionaries/unit_dictionary.json"
)["normalization"]
_UNIT_DIMENSIONS = {
    canonical.casefold(): dimension
    for dimension, units in _UNIT_NORMALIZATION.items()
    for canonical in units
}


@dataclass(frozen=True)
class AnalyzerDefinition:
    analyzer_id: str
    name: str
    component_context: str
    attributes: dict[str, tuple[str, ...]]
    dimensions: dict[str, str]
    method: str
    version: str = "1.3.0"
    rule_version: str = "1.0.0"


_DEFINITIONS = (
    AnalyzerDefinition(
        "cpu",
        "CPU Analyzer",
        r"\b(cpu|processor|intel\s+core|amd\s+(ryzen|epyc|threadripper)|xeon)\b",
        {
            "cpu_model": ("cpu model", "processor model", "cpu name"),
            "cpu.architecture": ("cpu architecture", "processor architecture"),
            "cpu_core_count": ("cpu cores", "core count", "cores"),
            "cpu.threads": ("cpu threads", "thread count", "threads"),
            "cpu.cache_l1": ("l1 cache", "cache l1"),
            "cpu.cache_l2": ("l2 cache", "cache l2"),
            "cpu.cache_l3": ("l3 cache", "cache l3"),
            "cpu.base_frequency": ("base frequency", "base clock"),
            "cpu.socket": ("cpu socket", "processor socket"),
            "cpu.current_frequency": (
                "cpu clock",
                "cpu frequency",
                "processor clock",
                "core clock",
            ),
            "cpu.boost_frequency": ("boost frequency", "turbo frequency"),
            "cpu.instruction_set": ("instruction set", "supported isa"),
            "cpu_temperature": ("cpu temperature", "cpu temp", "processor temperature"),
            "cpu.package_temperature": ("cpu package temperature", "cpu package temp"),
            "cpu.core_voltage_reported": ("core vid", "cpu core vid", "cpu core voltage"),
            "cpu.utilization": ("cpu utilization", "cpu usage", "processor utilization"),
            "cpu.tdp": ("cpu tdp", "thermal design power"),
            "cpu.package_power": ("cpu package power", "processor power"),
            "cpu.thermal_limit": ("cpu thermal limit", "tjmax", "t junction max"),
            "power_thermal.thermal_throttling": ("cpu thermal throttling", "cpu throttling"),
            "cpu.spec_score": ("cpu benchmark score", "spec cpu score"),
        },
        {
            "cpu_temperature": "temperature",
            "cpu.package_temperature": "temperature",
            "cpu.core_voltage_reported": "voltage",
            "cpu.utilization": "percentage",
            "cpu.current_frequency": "frequency",
            "cpu.tdp": "power",
            "cpu.package_power": "power",
        },
        "cpu",
    ),
    AnalyzerDefinition(
        "gpu",
        "GPU Analyzer",
        r"\b(gpu|graphics|nvidia|geforce|radeon|intel\s+arc)\b",
        {
            "gpu_model": ("gpu model", "graphics card", "graphics processor"),
            "gpu.vendor": ("gpu vendor", "gpu manufacturer"),
            "gpu.driver_version": ("gpu driver version", "graphics driver version"),
            "gpu.architecture": ("gpu architecture", "graphics architecture"),
            "gpu.compute_units": ("compute units", "gpu compute units"),
            "gpu.vram_capacity": (
                "vram capacity",
                "gpu memory capacity",
                "gpu memory gb",
                "video memory capacity",
            ),
            "gpu.vram_used": ("gpu memory used", "vram used", "video memory used"),
            "gpu.memory_bandwidth": ("gpu memory bandwidth", "memory bandwidth"),
            "gpu.clock": ("gpu core clock", "gpu clock", "graphics clock"),
            "gpu.memory_clock": ("gpu memory clock", "vram clock", "video memory clock"),
            "gpu.utilization": ("gpu utilization", "graphics utilization", "gpu usage"),
            "gpu_temperature": ("gpu temperature", "gpu temp"),
            "gpu.power_draw": ("gpu power", "gpu power draw", "gpu power consumption"),
            "gpu.power_limit": ("gpu power limit", "board power"),
            "gpu.benchmark_score": ("gpu benchmark score", "graphics benchmark score"),
            "gpu.frames_per_second": ("fps", "frames per second", "average fps"),
        },
        {
            "gpu.vram_used": "information",
            "gpu.vram_capacity": "information",
            "gpu.memory_bandwidth": "data_rate",
            "gpu.clock": "frequency",
            "gpu.memory_clock": "frequency",
            "gpu.utilization": "percentage",
            "gpu_temperature": "temperature",
            "gpu.power_draw": "power",
            "gpu.power_limit": "power",
        },
        "gpu",
    ),
    AnalyzerDefinition(
        "memory",
        "Memory Analyzer",
        r"\b(memory|ram|dram|dimm|ddr[0-9]|lpddr|gddr|hbm)\b",
        {
            "memory_type": ("memory type", "dram type", "ddr4", "ddr5", "ddr6"),
            "memory.system_type": ("ram type", "system memory type", "system ram type"),
            "memory_capacity": ("memory capacity", "module capacity"),
            "memory.system_capacity": ("ram capacity", "system memory capacity", "installed ram capacity"),
            "memory.system_speed": ("ram speed", "system memory speed", "system ram speed"),
            "memory.rank": ("memory rank", "rank count", "rank"),
            "memory.data_rate": ("memory data rate", "data rate", "transfer rate"),
            "memory.frequency": ("memory frequency", "memory clock", "dram clock"),
            "memory.usage": (
                "memory utilization",
                "ram utilization",
                "memory usage percentage",
                "ram usage percentage",
            ),
            "memory.timings": ("memory timings", "timings", "cas latency", "cl"),
            "memory.voltage": ("memory voltage", "dram voltage", "vdd"),
            "memory.ecc": ("ecc enabled", "ecc support", "error correction"),
            "memory.dimm_slots_used": ("dimm slots used", "memory slots used"),
            "memory.dimm_slots_total": ("dimm slots total", "total dimm slots"),
            "memory.spd_part_number": ("spd part number", "memory part number"),
            "memory.channel": ("memory channel", "channel count", "memory channels"),
            "memory.error_count": ("memory errors", "ecc errors", "corrected errors", "uncorrected errors"),
            "memory.stability_status": ("memory stability", "memory test status", "memory test result"),
        },
        {
            "memory.system_capacity": "information",
            "memory.system_speed": "data_rate",
            "memory_capacity": "information",
            "memory.data_rate": "data_rate",
            "memory.frequency": "frequency",
            "memory.usage": "percentage",
            "memory.voltage": "voltage",
        },
        "memory",
    ),
    AnalyzerDefinition(
        "storage",
        "Storage Analyzer",
        r"\b(storage|ssd|hdd|nvme|sata|sas|scsi|drive|disk)\b",
        {
            "storage_model": ("storage model", "drive model", "disk model", "ssd model"),
            "storage.type": ("storage type", "drive type"),
            "storage_capacity": ("storage capacity", "capacity"),
            "storage.interface": ("storage interface", "interface type", "drive interface", "protocol"),
            "storage.health_percent": ("smart health percent", "storage health percent", "drive health percent"),
            "storage.smart_attributes": ("smart attributes", "smart data", "smart log"),
            "storage.percentage_used": ("percentage used", "life used", "wear level"),
            "storage.life_remaining_percent": ("ssd life remaining", "storage life remaining", "drive life remaining"),
            "storage.available_spare": ("available spare", "available spare percentage"),
            "storage.power_on_hours": ("power on hours", "power-on hours"),
            "storage.iops": ("iops", "input output operations per second"),
            "storage.read_throughput": ("read throughput", "read bandwidth"),
            "storage.write_throughput": ("write throughput", "write bandwidth"),
            "storage.read_latency": ("read latency",),
            "storage.write_latency": ("write latency",),
            "storage.media_errors": ("media errors", "uncorrectable errors"),
            "storage.health_status": ("storage health status", "drive health status", "smart health status"),
            "nvme.critical_warning": ("nvme critical warning", "nvme critical warning flags"),
        },
        {
            "storage.health_percent": "percentage",
            "storage.percentage_used": "percentage",
            "storage.life_remaining_percent": "percentage",
            "storage.available_spare": "percentage",
            "storage.power_on_hours": "time",
            "storage.iops": "count",
            "storage.read_throughput": "data_rate",
            "storage.write_throughput": "data_rate",
            "storage.read_latency": "time",
            "storage.write_latency": "time",
        },
        "storage",
    ),
    AnalyzerDefinition(
        "firmware",
        "Firmware Analyzer",
        r"\b(bios|uefi|firmware|acpi|device tree|system firmware)\b",
        {
            "bios_version": ("bios version", "uefi version"),
            "smbios_version": ("smbios version",),
            "firmware_version": ("firmware version", "microcode version"),
            "firmware.release_date": ("bios release date", "firmware release date"),
            "firmware.uefi_enabled": ("uefi enabled", "uefi support"),
            "firmware.status": ("firmware status",),
            "firmware.configuration": ("firmware configuration", "bios setting", "uefi setting"),
            "firmware.acpi_device": ("acpi device", "acpi hardware id", "device path"),
            "firmware.event": ("firmware event", "firmware log", "boot event"),
            "firmware.error": ("firmware error", "bios error", "uefi error", "boot error"),
            "secure_boot": ("secure boot", "secure boot state"),
        },
        {},
        "firmware",
    ),
    AnalyzerDefinition(
        "connectivity",
        "Connectivity Analyzer",
        r"\b(pcie|pci express|usb|sata|sas|nvme|thunderbolt|ethernet|link)\b",
        {
            "pcie.link_speed": ("pcie link speed", "pci express link speed", "link speed"),
            "pcie.negotiated_lane_width": ("negotiated lane width", "current lane width"),
            "pcie.max_lane_width": ("maximum lane width", "max lane width"),
            "usb.version": ("usb version", "usb generation"),
            "usb.speed": ("usb speed", "usb link speed"),
            "sata.link_speed": ("sata link speed",),
            "sas.link_rate": ("sas link rate",),
            "nvme.version": ("nvme version",),
            "connectivity.compatibility": ("interface compatibility", "compatible interface"),
            "connectivity.status": ("connection status", "link status", "connection state"),
            "connectivity.bandwidth": ("link bandwidth", "interface bandwidth", "connection bandwidth"),
        },
        {"connectivity.bandwidth": "data_rate"},
        "connectivity",
    ),
    AnalyzerDefinition(
        "power",
        "Power Analyzer",
        r"\b(power|psu|voltage|current|watt|efficiency|pmbus|atx)\b",
        {
            "power_thermal.input_voltage": ("input voltage", "psu input voltage"),
            "power_thermal.output_voltage": ("output voltage", "rail voltage", "12v rail voltage"),
            "power_thermal.output_current": ("output current", "current draw", "psu current"),
            "power_thermal.output_power": ("output power", "power consumption", "power draw"),
            "power_thermal.psu_efficiency": ("psu efficiency", "power supply efficiency"),
            "power_thermal.power_factor": ("power factor",),
            "power_thermal.energy": ("energy consumption", "energy used"),
            "power_thermal.power_limit": ("power limit", "power cap"),
        },
        {
            "power_thermal.input_voltage": "voltage",
            "power_thermal.output_voltage": "voltage",
            "power_thermal.output_current": "current",
            "power_thermal.output_power": "power",
            "power_thermal.psu_efficiency": "percentage",
            "power_thermal.energy": "energy",
            "power_thermal.power_limit": "power",
        },
        "power",
    ),
    AnalyzerDefinition(
        "thermal",
        "Thermal Analyzer",
        r"\b(thermal|temperature|temp|cooling|fan|pump|throttling|heatsink)\b",
        {
            "cpu_temperature": ("cpu temperature", "cpu temp"),
            "cpu.package_temperature": ("cpu package temperature", "cpu package temp"),
            "gpu_temperature": ("gpu temperature", "gpu temp"),
            "gpu.hotspot_temperature": (
                "gpu hotspot temperature",
                "hotspot temperature",
            ),
            "memory_temperature": ("memory temperature", "ram temperature"),
            "storage_temperature": (
                "storage temperature",
                "ssd temperature",
                "drive temperature",
                "disk temperature",
            ),
            "power_thermal.temperature": ("temperature", "thermal temperature"),
            "cpu.thermal_limit": ("cpu thermal limit", "thermal limit", "tjmax"),
            "power_thermal.thermal_trip_point": ("thermal trip point", "trip temperature"),
            "power_thermal.fan_speed": ("fan speed", "fan rpm"),
            "power_thermal.pump_speed": ("pump speed", "pump rpm"),
            "power_thermal.thermal_throttling": ("thermal throttling", "thermal throttle"),
            "power_thermal.ambient_temperature": ("ambient temperature", "ambient temp"),
            "power_thermal.humidity": ("humidity", "relative humidity"),
            "power_thermal.cooling_effectiveness": ("cooling effectiveness", "cooling efficiency"),
        },
        {
            "cpu_temperature": "temperature",
            "cpu.package_temperature": "temperature",
            "gpu_temperature": "temperature",
            "gpu.hotspot_temperature": "temperature",
            "memory_temperature": "temperature",
            "storage_temperature": "temperature",
            "power_thermal.temperature": "temperature",
            "cpu.thermal_limit": "temperature",
            "power_thermal.thermal_trip_point": "temperature",
            "power_thermal.fan_speed": "rotation",
            "power_thermal.pump_speed": "rotation",
            "power_thermal.ambient_temperature": "temperature",
            "power_thermal.humidity": "percentage",
        },
        "thermal",
    ),
    AnalyzerDefinition(
        "diagnostic",
        "Hardware Diagnostic Analyzer",
        r"\b(error|failure|fault|diagnostic|health|status|sensor)\b",
        {
            "diagnostic.error_code": ("error code", "fault code", "event id"),
            "device_status": ("device status", "health status", "sensor status"),
            "firmware.status": ("firmware status",),
            "sensor.health": ("sensor health", "health state"),
            "diagnostic.failure_indicator": ("failure indicator", "hardware failure", "failed"),
            "diagnostic.root_cause_candidate": ("root cause", "diagnostic cause"),
            "power_thermal.thermal_throttling": ("thermal throttling", "thermal throttle"),
            "storage.media_errors": ("media errors", "uncorrectable errors"),
            "memory.error_count": ("memory errors", "ecc errors", "hardware errors"),
        },
        {},
        "diagnostic",
    ),
    AnalyzerDefinition(
        "performance",
        "Performance Analyzer",
        r"\b(performance|benchmark|fps|throughput|latency|utilization|score)\b",
        {
            "cpu.spec_score": ("cpu benchmark score", "spec cpu score", "cpu score"),
            "gpu.benchmark_score": ("gpu benchmark score", "graphics benchmark score", "benchmark score"),
            "gpu.frames_per_second": ("fps", "frames per second", "average fps"),
            "performance.throughput": ("throughput", "operations per second"),
            "performance.latency": ("latency", "response time"),
            "cpu.utilization": ("cpu utilization", "cpu usage"),
            "gpu.utilization": ("gpu utilization", "gpu usage"),
            "performance.timestamp": ("timestamp", "sample time", "benchmark time"),
        },
        {
            "performance.latency": "time",
            "cpu.utilization": "percentage",
            "gpu.utilization": "percentage",
        },
        "performance",
    ),
)


def _normalize(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value).casefold()).strip()


def _matches_alias(value: Any, aliases: tuple[str, ...]) -> bool:
    normalized = f" {_normalize(value)} "
    return any(
        f" {_normalize(alias)} " in normalized
        for alias in aliases
        if _normalize(alias)
    )


def _is_missing(value: Any) -> bool:
    return pd.api.types.is_scalar(value) and bool(pd.isna(value))


def _json_value(value: Any) -> Any:
    if _is_missing(value):
        return None
    if hasattr(value, "item") and callable(value.item):
        return value.item()
    if hasattr(value, "isoformat") and callable(value.isoformat):
        return value.isoformat()
    return value


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    match = re.match(
        r"^\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)",
        str(value),
    )
    if not match:
        return None
    try:
        number = float(match.group(1))
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def _has_nonzero_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return value != 0
    text = str(value).strip()
    try:
        return int(text, 0) != 0
    except ValueError:
        number = _number(text)
        return number is not None and number != 0


def _is_version_attribute(attribute: str) -> bool:
    return attribute.endswith("_version") or ".version" in attribute


def _unit_dimension(unit: Any) -> str | None:
    normalized = _safe_unit_label(str(unit)) if unit is not None else None
    return _UNIT_DIMENSIONS.get(normalized.casefold()) if normalized else None


def _safe_unit_label(unit: str | None) -> str | None:
    try:
        return normalize_unit_label(unit)
    except ValueError:
        return None


def _input_schema(definition: AnalyzerDefinition) -> dict[str, Any]:
    attributes = {
        attribute: {
            "type": ["string", "number", "boolean", "null", "array", "object"],
        }
        for attribute in definition.attributes
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": (
            "https://aistudymate.local/schemas/hardware-analyzers/"
            f"{definition.analyzer_id}-input-1.0.json"
        ),
        "title": f"{definition.name} input",
        "type": "object",
        "required": ["analyzer_id", "source", "records"],
        "properties": {
            "analyzer_id": {"const": definition.analyzer_id},
            "source": {
                "type": "object",
                "required": ["filename", "row_count"],
                "properties": {
                    "filename": {"type": "string"},
                    "row_count": {"type": "integer", "minimum": 0},
                },
                "additionalProperties": False,
            },
            "records": {
                "type": "array",
                "items": {
                    "type": "object",
                    "required": ["source_row", "attributes", "evidence"],
                    "properties": {
                        "source_row": {"type": "integer", "minimum": 1},
                        "attributes": {
                            "type": "object",
                            "properties": attributes,
                            "additionalProperties": False,
                        },
                        "evidence": {
                            "type": "array",
                            "items": {"type": "object"},
                        },
                    },
                    "additionalProperties": False,
                },
            },
        },
        "additionalProperties": False,
    }


def get_specialized_analyzer_schemas() -> dict[str, Any]:
    return {
        "output_schema": _OUTPUT_SCHEMA,
        "input_schemas": {
            definition.analyzer_id: _input_schema(definition)
            for definition in _DEFINITIONS
        },
    }


def get_specialized_analyzer_contract_sources() -> list[dict[str, Any]]:
    return [
        {
            "analyzer_id": definition.analyzer_id,
            "version": definition.version,
            "fields": [
                target.removeprefix("attributes.")
                for target in definition.attributes
            ],
            "output_schema": _OUTPUT_SCHEMA,
        }
        for definition in _DEFINITIONS
    ]


def _profile_targets(profile: dict[str, Any]) -> dict[str, str]:
    return {
        str(column): str(target).removeprefix("attributes.")
        for column, target in profile.get("column_mapping", {}).items()
    }


def _semantic_targets(profile: dict[str, Any]) -> dict[tuple[int, str], str]:
    return {
        (int(item["source_row"]), str(item.get("source_value", ""))): str(
            item["target_attribute"]
        )
        for item in profile.get("semantic_mappings", [])
        if item.get("source_row") is not None
    }


def _context_columns(dataframe: pd.DataFrame) -> list[str]:
    return [
        str(column)
        for column in dataframe.columns
        if any(word in _normalize(column) for word in (
            "device", "component", "hardware", "product", "model",
            "processor", "graphics", "memory", "storage",
        ))
    ]


def _context_for_row(row: pd.Series, context_columns: list[str]) -> str:
    values = []
    for column in context_columns:
        value = row[column]
        if not _is_missing(value):
            values.append(str(value))
    return " ".join(values)


def _unit_for_column(
    dataframe: pd.DataFrame,
    column: str,
    row_index: Any,
    *,
    unit_columns: list[str],
    sensor_column: str | None,
    numeric_column_count: int,
) -> str | None:
    header_unit = unit_from_header(column)
    if header_unit:
        return header_unit
    common_suffix_unit = re.search(
        r"\s+(%|percent|percentage|GHz|MHz|kHz|Hz|MT/s|GT/s|Gb/s|GB/s|"
        r"TB|GB|MB|KB|rpm|W|mW|V|mV|A|mA)\s*$",
        column,
        re.I,
    )
    if common_suffix_unit:
        return common_suffix_unit.group(1).strip()
    suffix_unit = re.search(
        r"\s+(°?\s*c|°?\s*f|deg(?:rees?)?\s*[cf]|celsius|fahrenheit)\s*$",
        column,
        re.I,
    )
    if suffix_unit:
        return suffix_unit.group(1).strip()
    if sensor_column is not None or numeric_column_count == 1:
        for unit_column in unit_columns:
            value = dataframe.at[row_index, unit_column]
            if not _is_missing(value) and str(value).strip():
                return str(value).strip()
    value = dataframe.at[row_index, column]
    match = re.fullmatch(
        r"\s*[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\s+(.+?)\s*",
        str(value),
    )
    return match.group(1).strip() if match else None


def _build_input(
    dataframe: pd.DataFrame,
    definition: AnalyzerDefinition,
    profile: dict[str, Any],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    target_by_column = _profile_targets(profile)
    semantic_targets = _semantic_targets(profile)
    reverse_targets = {
        target: column
        for column, target in target_by_column.items()
    }
    sensor_column = reverse_targets.get("sensor_name") or next(
        (
            str(column)
            for column in dataframe.columns
            if _normalize(column) in {"metric name", "metric"}
        ),
        None,
    )
    value_column = reverse_targets.get("sensor_value") or next(
        (
            str(column)
            for column in dataframe.columns
            if _normalize(column) in {"metric value"}
        ),
        None,
    )
    device_column = reverse_targets.get("hardware.device_label")
    unit_column = reverse_targets.get("sensor.reading_unit") or next(
        (
            str(column)
            for column in dataframe.columns
            if _normalize(column) in {"metric unit"}
        ),
        None,
    )
    device_id_column = next(
        (
            str(column)
            for column in dataframe.columns
            if _normalize(column) in {
                "device id",
                "hardware device id",
                "asset id",
            }
        ),
        None,
    )
    unit_columns = [
        str(column)
        for column in dataframe.columns
        if _normalize(column) in {
            "unit", "units", "uom", "measurement unit", "reading unit",
        }
    ]
    numeric_column_count = sum(
        pd.to_numeric(dataframe[column], errors="coerce").notna().any()
        for column in dataframe.columns
    )
    rows_by_position: dict[int, dict[str, Any]] = {}
    evidence: list[dict[str, Any]] = []
    reserved = {
        sensor_column,
        value_column,
        unit_column,
        device_column,
    }
    context_columns = _context_columns(dataframe)
    column_candidates: list[
        tuple[str, list[tuple[str, str, bool]]]
    ] = []
    for column in dataframe.columns:
        source_column = str(column)
        if source_column in reserved:
            continue
        mapped_attribute = target_by_column.get(source_column)
        matches: list[tuple[str, str, bool]] = []
        for attribute, aliases in definition.attributes.items():
            if mapped_attribute == attribute:
                matches.append((attribute, attribute, True))
                continue
            alias = next(
                (
                    value
                    for value in aliases
                    if _matches_alias(source_column, (value,))
                ),
                None,
            )
            if alias is not None:
                matches.append((attribute, alias, False))
        if matches:
            if re.search(
                r"\b(cpu|gpu|memory|ram|storage|ssd|nvme|drive|disk)\b",
                source_column,
                re.I,
            ):
                matches = [
                    item
                    for item in matches
                    if item[0] != "power_thermal.temperature"
                ]
        if matches:
            column_candidates.append((source_column, matches))

    def add_observation(
        row_position: int,
        attribute: str,
        source_column: str,
        source_row: int,
        raw_value: Any,
        unit: str | None,
        matched_alias: str,
        context: str,
        source_label_column: str | None = None,
    ) -> None:
        if _is_missing(raw_value) or str(raw_value).strip() == "":
            return
        retained_value = _json_value(raw_value)
        if _is_version_attribute(attribute):
            retained_value = str(retained_value)
        expected_dimension = definition.dimensions.get(attribute)
        measurement = (
            normalize_measurement(
                retained_value,
                unit,
                expected_dimension=expected_dimension,
            )
            if expected_dimension or unit
            else None
        )
        compatibility = (
            measurement["unit_compatibility"]
            if measurement
            else "unknown"
        )
        item = {
            "attribute": attribute,
            "source_column": source_column,
            "source_row": source_row,
            "raw_value": retained_value,
            "unit_raw": unit,
            "unit": _safe_unit_label(unit),
            "unit_compatibility": compatibility,
            "matched_alias": matched_alias,
            "context": context,
        }
        if measurement:
            item.update({
                "numeric_value": measurement["numeric_value"],
                "normalized_value": measurement["normalized_value"],
                "normalized_unit": measurement["normalized_unit"],
                "unit_dimension": measurement["unit_dimension"],
                "conversion_applied": measurement["conversion_applied"],
                "conversion_method": measurement["conversion_method"],
                "conversion_rule_id": measurement["conversion_rule_id"],
                "conversion_rule_version": measurement[
                    "conversion_rule_version"
                ],
                "measurement_status": measurement["status"],
            })
        if device_id_column is not None:
            device_id = dataframe.iloc[row_position][device_id_column]
            if not _is_missing(device_id) and str(device_id).strip():
                item["device_id"] = str(device_id).strip()
        if source_label_column is not None:
            item["source_label_column"] = source_label_column
        rows_by_position.setdefault(
            row_position,
            {
                "source_row": source_row,
                "attributes": {},
                "evidence": [],
            },
        )
        rows_by_position[row_position]["attributes"][attribute] = retained_value
        rows_by_position[row_position]["evidence"].append(item)
        evidence.append(item)

    for row_position, (row_index, row) in enumerate(dataframe.iterrows()):
        row_context = _context_for_row(row, context_columns)
        try:
            indexed_source_row = int(row_index)
        except (TypeError, ValueError):
            indexed_source_row = None
        profile_source_row = (
            indexed_source_row + 2
            if indexed_source_row is not None
            else row_position + 2
        )
        source_row = (
            indexed_source_row + 1
            if dataframe.attrs.get("source_rows_are_excel_indices")
            and indexed_source_row is not None
            else profile_source_row
        )
        for source_column, matches in column_candidates:
            for attribute, matched_alias, mapped in matches:
                if (
                    not mapped
                    and attribute != "performance.timestamp"
                    and not re.search(
                        definition.component_context,
                        f"{source_column} {row_context}",
                        re.I,
                    )
                ):
                    continue
                unit = _unit_for_column(
                    dataframe,
                    source_column,
                    row_index,
                    unit_columns=unit_columns,
                    sensor_column=sensor_column,
                    numeric_column_count=numeric_column_count,
                )
                add_observation(
                    row_position,
                    attribute,
                    source_column,
                    source_row,
                    row[source_column],
                    unit,
                    str(matched_alias),
                    row_context,
                )

        if sensor_column and value_column:
            sensor_label = str(row[sensor_column]).strip()
            device_label = (
                str(row[device_column]).strip()
                if device_column and not _is_missing(row[device_column])
                else ""
            )
            profile_source_row = (
                indexed_source_row + 2
                if indexed_source_row is not None
                else row_position + 2
            )
            semantic_attribute = semantic_targets.get(
                (profile_source_row, sensor_label)
            )
            for attribute, aliases in definition.attributes.items():
                if semantic_attribute == attribute:
                    matched_alias = attribute
                else:
                    matched_alias = next(
                        (
                            alias
                            for alias in aliases
                            if _matches_alias(sensor_label, (alias,))
                            and re.search(
                                definition.component_context,
                                f"{sensor_label} {device_label}",
                                re.I,
                            )
                        ),
                        None,
                    )
                if matched_alias:
                    unit = (
                        str(row[unit_column]).strip()
                        if unit_column
                        and not _is_missing(row[unit_column])
                        else None
                    )
                    add_observation(
                        row_position,
                        attribute,
                        value_column,
                        source_row,
                        row[value_column],
                        unit,
                        str(matched_alias),
                        f"{sensor_label} {device_label}".strip(),
                        sensor_column,
                    )

            if device_column and not _is_missing(row[device_column]):
                device_value = str(row[device_column]).strip()
                model_targets = {
                    "cpu": ("cpu_model", r"\b(intel\s+core|amd\s+(ryzen|epyc)|xeon|threadripper)\b"),
                    "gpu": ("gpu_model", r"\b(nvidia|geforce|radeon|intel\s+arc)\b"),
                    "memory": ("memory_type", r"\b(ddr[0-9]|lpddr|gddr|hbm)\b"),
                    "storage": ("storage_model", r"\b(ssd|hdd|nvme|sata|sas)\b"),
                }
                model_spec = model_targets.get(definition.analyzer_id)
                if model_spec and re.search(model_spec[1], device_value, re.I):
                    add_observation(
                        row_position,
                        model_spec[0],
                        device_column,
                        source_row,
                        device_value,
                        None,
                        model_spec[0],
                        device_value,
                    )

    input_data = {
        "analyzer_id": definition.analyzer_id,
        "source": {
            "filename": str(
                dataframe.attrs.get("source_filename", "hardware_upload")
            ),
            "row_count": len(dataframe.index),
        },
        "records": [
            rows_by_position[position]
            for position in sorted(rows_by_position)
        ],
    }
    return input_data, evidence


def _numeric_observation_value(item: dict[str, Any]) -> float | None:
    if item.get("unit_compatibility") == "incompatible":
        return None
    normalized = item.get("normalized_value")
    if normalized is not None:
        return _number(normalized)
    if item.get("measurement_status") in {
        "unsupported_unit",
        "ambiguous_unit",
        "conflicting_units",
        "invalid_conversion",
        "incompatible_unit",
    }:
        return None
    return _number(item["raw_value"])


def _summarize_metrics(
    definition: AnalyzerDefinition,
    evidence: list[dict[str, Any]],
) -> dict[str, Any]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for item in evidence:
        grouped.setdefault(item["attribute"], []).append(item)
    summaries = {}
    for attribute, items in grouped.items():
        is_version = _is_version_attribute(attribute)
        is_bitfield = attribute == "nvme.critical_warning"
        numbers = [] if is_version or is_bitfield else [
            number
            for item in items
            if (number := _numeric_observation_value(item)) is not None
        ]
        numeric_items = [
            item for item in items
            if not is_version
            and not is_bitfield
            and _numeric_observation_value(item) is not None
        ]
        unit_keys = {
            item.get("normalized_unit")
            or (
                _safe_unit_label(item["unit_raw"])
                if item.get("unit_raw")
                else None
            )
            for item in numeric_items
        }
        expected_dimension = definition.dimensions.get(attribute)
        missing_explicit_units = expected_dimension is not None and any(
            not item.get("unit_raw") for item in numeric_items
        )
        has_incompatible_measurement = any(
            item.get("unit_compatibility") == "incompatible"
            or item.get("measurement_status") in {
                "unsupported_unit",
                "conflicting_units",
                "invalid_conversion",
                "incompatible_unit",
            }
            for item in items
        )
        is_device_score = attribute == "storage.health_percent" and len({
            str(item.get("device_id"))
            for item in items
            if item.get("device_id")
        }) > 1
        comparable_units = (
            len(unit_keys) <= 1
            and not missing_explicit_units
            and not has_incompatible_measurement
            and not is_device_score
        )
        units = sorted({
            str(item["unit_raw"])
            for item in items
            if item.get("unit_raw")
        })
        normalized_units = {
            item.get("normalized_unit")
            or _safe_unit_label(item["unit_raw"])
            for item in numeric_items
            if item.get("unit_raw")
        }
        normalized_units.update(
            None
            for item in numeric_items
            if not item.get("unit_raw")
        )
        summaries[attribute] = {
            "observation_count": len(items),
            "numeric_count": len(numbers),
            "minimum": min(numbers) if numbers and comparable_units else None,
            "maximum": max(numbers) if numbers and comparable_units else None,
            "mean": mean(numbers) if numbers and comparable_units else None,
            "unit": (
                next(iter(normalized_units))
                if len(normalized_units) == 1
                else None
            ),
            "observed_units": units,
            "observations": [
                {
                    "device_id": item.get("device_id"),
                    "source_column": item["source_column"],
                    "source_row": item["source_row"],
                    "unit": item.get("unit"),
                    "raw_value": item["raw_value"],
                    "normalized_value": item.get("normalized_value"),
                    "normalized_unit": item.get("normalized_unit"),
                    "conversion_applied": item.get("conversion_applied", False),
                    "conversion_method": item.get("conversion_method"),
                    "conversion_rule_id": item.get("conversion_rule_id"),
                    "conversion_rule_version": item.get(
                        "conversion_rule_version"
                    ),
                }
                for item in items
            ],
            "numeric_aggregation_status": (
                "not_applicable_version_string"
                if is_version
                else "not_applicable_bitfield"
                if is_bitfield
                else "not_aggregated_across_devices"
                if is_device_score
                else "comparable"
                if comparable_units
                else "not_comparable_units"
            ),
            "expected_unit_dimension": expected_dimension,
        }
    return summaries


def _run_anomaly_checks(
    analyzer_id: str,
    metrics: dict[str, Any],
    evidence: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    anomalies: list[dict[str, Any]] = []
    findings: list[dict[str, Any]] = []

    def check_range(
        attribute: str,
        *,
        minimum: float | None = None,
        maximum: float | None = None,
        required_unit: str | None = None,
        severity: str = "warning",
        rule_id: str,
        message: str,
    ) -> None:
        for item in evidence:
            if item["attribute"] != attribute:
                continue
            if (
                required_unit is not None
                and (
                    not item.get("unit_raw")
                    or (
                        item.get("normalized_unit")
                        or _safe_unit_label(item["unit_raw"])
                    ) != required_unit
                )
            ):
                continue
            number = _numeric_observation_value(item)
            if number is None:
                continue
            if (minimum is not None and number < minimum) or (
                maximum is not None and number > maximum
            ):
                anomalies.append({
                    "rule_id": rule_id,
                    "severity": severity,
                    "message": message,
                    "value": item["raw_value"],
                    "evidence": [item],
                    "threshold_basis": "deterministic screening rule; not a device-specific limit",
                })

    def check_status(
        attributes: tuple[str, ...],
        tokens: tuple[str, ...],
        *,
        rule_id: str,
        message: str,
        severity: str = "warning",
    ) -> None:
        for item in evidence:
            if item["attribute"] not in attributes:
                continue
            value = str(item["raw_value"]).strip().casefold()
            if any(token in value for token in tokens):
                anomalies.append({
                    "rule_id": rule_id,
                    "severity": severity,
                    "message": message,
                    "value": item["raw_value"],
                    "evidence": [item],
                })

    if analyzer_id == "cpu":
        check_range("cpu_core_count", minimum=1, severity="error", rule_id="cpu_core_count_positive", message="CPU core count must be positive.")
        check_range("cpu.threads", minimum=1, severity="error", rule_id="cpu_thread_count_positive", message="CPU thread count must be positive.")
        check_range("cpu.utilization", minimum=0, maximum=100, required_unit="%", severity="error", rule_id="cpu_utilization_bounds", message="CPU utilization is outside 0-100%.")
        check_range("cpu_temperature", maximum=100, required_unit="Cel", severity="warning", rule_id="cpu_temperature_screen", message="CPU temperature exceeds the generic 100 C screening threshold.")
        check_range("cpu.package_temperature", maximum=100, required_unit="Cel", severity="warning", rule_id="cpu_package_temperature_screen", message="CPU package temperature exceeds the generic 100 C screening threshold.")
        cpu_counts_by_row: dict[tuple[str, Any], dict[str, dict[str, Any]]] = {}
        for item in evidence:
            attribute = item["attribute"]
            if attribute not in {"cpu_core_count", "cpu.threads"}:
                continue
            key = (
                str(item.get("device_id") or ""),
                item["source_row"],
            )
            cpu_counts_by_row.setdefault(key, {})[attribute] = item
        for counts in cpu_counts_by_row.values():
            core_item = counts.get("cpu_core_count")
            thread_item = counts.get("cpu.threads")
            if core_item is None or thread_item is None:
                continue
            core_count = _numeric_observation_value(core_item)
            threads = _numeric_observation_value(thread_item)
            if core_count is not None and threads is not None and threads < core_count:
                findings.append({
                    "id": "cpu_threads_below_cores",
                    "severity": "review",
                    "device_id": core_item.get("device_id"),
                    "message": "Reported logical threads are fewer than reported cores; verify hybrid-core reporting and source semantics.",
                    "evidence": [core_item, thread_item],
                })
        check_status(("power_thermal.thermal_throttling",), ("true", "yes", "throttled", "active"), rule_id="cpu_thermal_throttling_reported", message="Source reports CPU thermal throttling.")
    elif analyzer_id == "gpu":
        check_range("gpu.utilization", minimum=0, maximum=100, required_unit="%", severity="error", rule_id="gpu_utilization_bounds", message="GPU utilization is outside 0-100%.")
        check_range("gpu_temperature", maximum=100, required_unit="Cel", severity="warning", rule_id="gpu_temperature_screen", message="GPU temperature exceeds the generic 100 C screening threshold.")
    elif analyzer_id == "memory":
        check_range("memory.usage", minimum=0, maximum=100, required_unit="%", severity="error", rule_id="memory_usage_bounds", message="Memory usage is outside 0-100%.")
        check_range("memory.error_count", minimum=0, severity="error", rule_id="memory_error_count_nonnegative", message="Memory error count is negative.")
        check_range("memory.data_rate", minimum=0, severity="error", rule_id="memory_data_rate_nonnegative", message="Memory data rate is negative.")
        check_status(("memory.stability_status",), ("fail", "error", "unstable"), rule_id="memory_stability_failure", message="Source reports a failed or unstable memory test.", severity="error")
        for item in evidence:
            if item["attribute"] == "memory.error_count" and (_numeric_observation_value(item) or 0) > 0:
                anomalies.append({
                    "rule_id": "memory_errors_reported",
                    "severity": "warning",
                    "message": "One or more memory errors are reported.",
                    "value": item["raw_value"],
                    "evidence": [item],
                })
    elif analyzer_id == "storage":
        check_range("storage.health_percent", minimum=0, maximum=100, required_unit="%", severity="error", rule_id="storage_health_percent_bounds", message="Reported storage health is outside 0-100%.")
        check_range("storage.percentage_used", minimum=0, maximum=100, required_unit="%", severity="error", rule_id="storage_wear_bounds", message="Storage percentage used is outside 0-100%.")
        check_range("storage.life_remaining_percent", minimum=10, required_unit="%", severity="warning", rule_id="storage_life_remaining_low", message="Reported storage life remaining is below 10%.")
        check_range("storage.available_spare", minimum=10, required_unit="%", severity="warning", rule_id="storage_available_spare_low", message="Available spare is below the generic 10% screening threshold.")
        check_range("storage.media_errors", minimum=0, severity="error", rule_id="storage_media_errors_nonnegative", message="Storage media error count is negative.")
        for item in evidence:
            if item["attribute"] == "storage.media_errors" and (_numeric_observation_value(item) or 0) > 0:
                anomalies.append({
                    "rule_id": "storage_media_errors_reported",
                    "severity": "warning",
                    "message": "Storage reports media errors.",
                    "value": item["raw_value"],
                    "evidence": [item],
                })
        check_status(("storage.health_status",), ("failed", "critical", "bad"), rule_id="storage_health_reported_bad", message="Source reports a critical storage health state.", severity="error")
        for item in evidence:
            if (
                item["attribute"] == "nvme.critical_warning"
                and _has_nonzero_flag(item["raw_value"])
            ):
                findings.append({
                    "id": "nvme_critical_warning_reported",
                    "severity": "warning",
                    "message": (
                        "A non-zero NVMe critical-warning value was reported. "
                        "Review the source and device-specific interpretation; "
                        "no failure cause is inferred."
                    ),
                    "evidence": [item],
                })
    elif analyzer_id == "firmware":
        check_status(("firmware.error", "firmware.event", "firmware.status"), ("error", "failed", "failure", "fatal"), rule_id="firmware_error_reported", message="Firmware or device log contains an error/failure status.", severity="error")
        for item in evidence:
            if item["attribute"] == "firmware.error":
                findings.append({
                    "id": "firmware_error_requires_context",
                    "severity": "review",
                    "message": "Firmware error was retained for investigation; no root cause is inferred.",
                    "evidence": [item],
                })
            if (
                item["attribute"] == "firmware.status"
                and str(item["raw_value"]).strip().casefold()
                in {"update available", "update recommended", "update required"}
            ):
                findings.append({
                    "id": "firmware_update_available",
                    "severity": "review",
                    "status": "requires_review",
                    "message": (
                        "The source reports a firmware update opportunity. "
                        "Verify the device model and vendor release notes "
                        "before applying an update."
                    ),
                    "evidence": [item],
                })
    elif analyzer_id == "connectivity":
        max_width = metrics.get("pcie.max_lane_width", {}).get("maximum")
        negotiated = metrics.get("pcie.negotiated_lane_width", {}).get("maximum")
        if max_width is not None and negotiated is not None and negotiated > max_width:
            anomalies.append({
                "rule_id": "pcie_negotiated_width_exceeds_maximum",
                "severity": "error",
                "message": "Negotiated PCIe lane width exceeds the reported maximum width.",
                "evidence": [
                    item for item in evidence
                    if item["attribute"] in {
                        "pcie.max_lane_width",
                        "pcie.negotiated_lane_width",
                    }
                ],
            })
        check_status(("connectivity.status",), ("disconnected", "down", "failed"), rule_id="connectivity_link_down", message="Source reports a disconnected or down link.", severity="error")
    elif analyzer_id == "power":
        for attribute in (
            "power_thermal.input_voltage",
            "power_thermal.output_voltage",
            "power_thermal.output_current",
            "power_thermal.output_power",
        ):
            check_range(attribute, minimum=0, severity="error", rule_id=f"{attribute}_nonnegative", message=f"{attribute} is negative.")
        check_range("power_thermal.psu_efficiency", minimum=0, maximum=100, required_unit="%", severity="error", rule_id="psu_efficiency_bounds", message="PSU efficiency is outside 0-100%.")
        check_range("power_thermal.power_factor", minimum=0, maximum=1, severity="warning", rule_id="power_factor_bounds", message="Power factor is outside the expected 0-1 range.")
        power_evidence = [
            item
            for item in evidence
            if item["attribute"] in {
                "power_thermal.output_power",
                "power_thermal.power_limit",
            }
        ]
        observed_units: dict[str, set[str]] = {}
        for item in power_evidence:
            if (
                item.get("unit_raw")
                and _unit_dimension(item["unit_raw"]) == "power"
            ):
                observed_units.setdefault(item["attribute"], set()).add(
                    item.get("normalized_unit")
                    or _safe_unit_label(item["unit_raw"])
                )
        units_match = (
            set(observed_units)
            == {"power_thermal.output_power", "power_thermal.power_limit"}
            and len(observed_units["power_thermal.output_power"]) == 1
            and observed_units["power_thermal.output_power"]
            == observed_units["power_thermal.power_limit"]
            and len(observed_units["power_thermal.power_limit"]) == 1
            and all(
                item["unit_compatibility"] == "compatible"
                for item in power_evidence
            )
        )
        consumption = metrics.get("power_thermal.output_power", {}).get("maximum")
        limit = metrics.get("power_thermal.power_limit", {}).get("minimum")
        if (
            units_match
            and consumption is not None
            and limit is not None
            and consumption > limit
        ):
            findings.append({
                "id": "power_limit_exceeded",
                "severity": "warning",
                "message": "Observed output power exceeds the supplied limit in matching reported units; verify that measurement scopes match.",
                "evidence": [
                    item for item in evidence
                    if item["attribute"] in {
                        "power_thermal.output_power",
                        "power_thermal.power_limit",
                    }
                ],
            })
    elif analyzer_id == "thermal":
        temperature_attributes = {
            "cpu_temperature",
            "cpu.package_temperature",
            "gpu_temperature",
            "power_thermal.temperature",
            "power_thermal.memory_temperature",
            "storage_temperature",
        }
        limit_attributes = {
            "cpu.thermal_limit",
            "power_thermal.thermal_trip_point",
        }
        temperatures_by_unit: dict[str, list[dict[str, Any]]] = {}
        limits_by_unit: dict[str, list[dict[str, Any]]] = {}
        for item in evidence:
            if not item.get("unit_raw"):
                continue
            unit = item.get("normalized_unit") or _safe_unit_label(
                item["unit_raw"]
            )
            if _unit_dimension(item["unit_raw"]) != "temperature":
                continue
            if item["attribute"] in temperature_attributes:
                temperatures_by_unit.setdefault(unit, []).append(item)
            elif item["attribute"] in limit_attributes:
                limits_by_unit.setdefault(unit, []).append(item)
        for unit in temperatures_by_unit.keys() & limits_by_unit.keys():
            temperature_values = [
                _numeric_observation_value(item)
                for item in temperatures_by_unit[unit]
            ]
            limit_values = [
                _numeric_observation_value(item)
                for item in limits_by_unit[unit]
            ]
            numeric_temperatures = [
                value for value in temperature_values if value is not None
            ]
            numeric_limits = [
                value for value in limit_values if value is not None
            ]
            if (
                numeric_temperatures
                and numeric_limits
                and max(numeric_temperatures) >= min(numeric_limits)
            ):
                anomalies.append({
                    "rule_id": "temperature_at_or_above_reported_limit",
                    "severity": "error",
                    "message": "A reported temperature meets or exceeds an explicitly supplied thermal limit in the same unit.",
                    "evidence": (
                        temperatures_by_unit[unit]
                        + limits_by_unit[unit]
                    ),
                })
        check_status(("power_thermal.thermal_throttling",), ("true", "yes", "throttled", "active"), rule_id="thermal_throttling_reported", message="Source reports thermal throttling.")
        celsius_temperatures = [
            _numeric_observation_value(item)
            for item in evidence
            if item["attribute"] in temperature_attributes
            and item.get("normalized_unit") == "Cel"
        ]
        celsius_temperatures = [
            value for value in celsius_temperatures if value is not None
        ]
        hot = celsius_temperatures and max(celsius_temperatures) >= 85
        fan_stopped = any(
            item["attribute"] == "power_thermal.fan_speed"
            and _numeric_observation_value(item) == 0
            for item in evidence
        )
        if hot and fan_stopped:
            findings.append({
                "id": "hot_device_with_zero_fan_speed",
                "severity": "review",
                "message": "A high temperature and zero fan speed co-occur; inspect cooling telemetry before attributing cause.",
                "evidence": evidence,
            })
    elif analyzer_id == "diagnostic":
        check_status(("device_status", "firmware.status", "sensor.health", "diagnostic.failure_indicator"), ("failed", "failure", "fault", "critical", "bad"), rule_id="hardware_failure_status_reported", message="Source reports a hardware or sensor failure state.", severity="error")
        error_codes = [
            item for item in evidence
            if item["attribute"] == "diagnostic.error_code"
        ]
        if error_codes:
            findings.append({
                "id": "error_codes_need_catalog_context",
                "severity": "review",
                "message": "Error codes were extracted but require a model/source-specific code catalog for interpretation.",
                "evidence": error_codes,
            })
        for item in evidence:
            if item["attribute"] not in {"device_status", "firmware.status"}:
                continue
            status_value = str(item["raw_value"]).strip().casefold()
            if status_value not in {
                "warning",
                "warn",
                "degraded",
                "requires review",
            }:
                continue
            findings.append({
                "type": "device_health_status",
                "severity": "warning",
                "device_id": item.get("device_id"),
                "source_column": item["source_column"],
                "source_row": item["source_row"],
                "raw_value": item["raw_value"],
                "status": "requires_review",
                "message": (
                    "The source reports a warning state. Review the device "
                    "status; this is not a diagnosis of hardware failure."
                ),
                "evidence": [item],
            })
        thermal_errors = [
            item for item in evidence
            if item["attribute"] in {
                "power_thermal.thermal_throttling",
                "cpu_temperature",
                "gpu_temperature",
                "storage.media_errors",
                "memory.error_count",
            }
        ]
        if thermal_errors:
            findings.append({
                "id": "diagnostic_symptoms_observed",
                "severity": "review",
                "message": "Diagnostic symptoms are available for correlation; they do not prove a root cause.",
                "evidence": thermal_errors,
            })
    elif analyzer_id == "performance":
        for attribute in (
            "gpu.frames_per_second",
            "performance.throughput",
            "performance.latency",
        ):
            check_range(attribute, minimum=0, severity="error", rule_id=f"{attribute}_nonnegative", message=f"{attribute} is negative.")
        findings.append({
            "id": "benchmark_baseline_required",
            "severity": "info",
            "message": "Performance degradation and comparative score require a comparable baseline, workload, and measurement conditions.",
        })

    return anomalies, findings


def _analyze_one(
    dataframe: pd.DataFrame,
    definition: AnalyzerDefinition,
    profile: dict[str, Any],
) -> dict[str, Any]:
    schema = _input_schema(definition)
    input_data, evidence = _build_input(dataframe, definition, profile)
    validation = validate_instance_against_schema(input_data, schema)
    if not validation["valid"]:
        raise ValueError(
            f"Specialized analyzer input failed its schema: "
            f"{definition.analyzer_id}: {validation['errors']}"
        )
    metrics = _summarize_metrics(definition, evidence)
    anomalies, findings = _run_anomaly_checks(
        definition.analyzer_id,
        metrics,
        evidence,
    )
    present_attributes = sorted(metrics)
    for item in [*findings, *anomalies]:
        if not item.get("evidence"):
            item["evidence_status"] = "not_applicable"
            item["evidence_explanation"] = (
                "This is a method or prerequisite note, not a claim about "
                "an observed device condition."
            )
    criteria = [
        {
            "id": "input_schema",
            "status": "pass" if validation["valid"] else "fail",
            "basis": "analyzer-specific JSON Schema validation",
        },
        {
            "id": "traceable_evidence",
            "status": "pass" if evidence else "not_assessed",
            "basis": "source column, row, raw value, and unit are retained",
        },
        {
            "id": "applicable_attributes",
            "status": "pass" if present_attributes else "not_assessed",
            "basis": "at least one analyzer attribute was mapped",
        },
        {
            "id": "unit_compatibility",
            "status": (
                "warning"
                if any(
                    item["unit_compatibility"] == "incompatible"
                    for item in evidence
                )
                else (
                    "pass"
                    if any(item.get("unit_raw") for item in evidence)
                    else "not_assessed"
                )
            ),
            "basis": (
                "explicit units and dimension compatibility; raw and "
                "normalized values are retained"
            ),
        },
        {
            "id": "anomaly_review",
            "status": "warning" if anomalies else (
                "pass" if present_attributes else "not_assessed"
            ),
            "basis": "deterministic screening rules for this analyzer",
        },
    ]
    field_count = len(present_attributes)
    confidence_level = (
        "high"
        if field_count >= 3 and validation["valid"] and len(evidence) >= 3
        else "medium"
        if field_count >= 1 and validation["valid"]
        else "low"
    )
    limitations = [
        "Screening rules are deterministic but are not hardware certification or device-specific operating limits.",
        "Raw values and units are retained alongside compatible normalized values; missing values are not imputed.",
    ]
    if (
        definition.analyzer_id == "memory"
        and "memory.frequency" in present_attributes
    ):
        limitations.append(
            "A reported memory clock does not by itself establish sustained "
            "stability or measured performance."
        )
    result = {
        "analyzer_id": definition.analyzer_id,
        "analyzer_version": definition.version,
        "rule_version": definition.rule_version,
        "name": definition.name,
        "status": "completed" if present_attributes else "insufficient_data",
        "status_reason": (
            None
            if present_attributes
            else "No analyzer attributes were mapped from the available input."
        ),
        "input_schema_id": schema["$id"],
        "output_schema_id": _OUTPUT_SCHEMA["$id"],
        "input_schema": schema,
        "contract": {
            "required_inputs": schema.get("required", []),
            "prerequisites": [
                "At least one analyzer attribute must map to source data for "
                "a completed result.",
                "A missing prerequisite is reported as insufficient_data, "
                "not as an analyzer execution failure.",
            ],
            "limitations": [
                "Detection does not establish standards compliance.",
                "Correlation does not establish causation.",
                "Accuracy is not certified without reviewed ground truth.",
                "Source measurements retain original values and units alongside compatible normalized values.",
                *(
                    [
                        "A reported memory clock alone does not establish sustained stability or measured performance."
                    ]
                    if definition.analyzer_id == "memory"
                    else []
                ),
            ],
            "error_behavior": (
                "Invalid input or output schema raises ValueError; "
                "insufficient data returns a valid result with its status."
            ),
        },
        "input_validation": validation,
        "attributes_present": present_attributes,
        "metrics": metrics,
        "findings": findings,
        "anomalies": anomalies,
        "evaluation": {
            "criteria": criteria,
            "passed_count": sum(
                item["status"] == "pass" for item in criteria
            ),
            "warning_count": sum(
                item["status"] == "warning" for item in criteria
            ),
            "not_assessed_count": sum(
                item["status"] == "not_assessed" for item in criteria
            ),
            "score": None,
            "score_status": "not_scored",
            "score_reason": (
                "No workload-matched reference benchmark or device-specific "
                "baseline was provided."
            ),
        },
        "evidence": evidence,
        "confidence": {
            "level": confidence_level,
            "basis": (
                f"{field_count} distinct attributes mapped; "
                f"{len(evidence)} source-linked observations; "
                "schema validity and contextual evidence considered."
            ),
        },
        "limitations": limitations,
    }
    output_validation = validate_instance_against_schema(
        result,
        _OUTPUT_SCHEMA,
    )
    if not output_validation["valid"]:
        raise ValueError(
            f"Specialized analyzer output failed its schema: "
            f"{definition.analyzer_id}"
        )
    return result


def analyze_specialized_hardware(
    dataframe: pd.DataFrame,
    *,
    hardware_profile: dict[str, Any] | None = None,
    selected_analyzer_ids: set[str] | None = None,
) -> dict[str, Any]:
    profile = hardware_profile or profile_hardware_dataframe(dataframe)
    from app.services.analysis_router import route_analysis

    filename = str(dataframe.attrs.get("source_filename", "hardware.csv"))
    file_format = Path(filename).suffix.casefold().lstrip(".") or "csv"
    detected_components = profile.get("taxonomy", {}).get(
        "detected_components",
        [],
    )
    routing_profile = {
        "file_format": file_format,
        "structure": {"row_count": len(dataframe.index)},
        "classification": {
            "domains": profile.get("hardware_categories", []),
            "entities": [
                item["id"]
                for item in detected_components
                if item.get("id")
            ],
            "data_types": ["telemetry"]
            if "attributes.sensor_name"
            in profile.get("column_mapping", {}).values()
            else [],
        },
        "unit_profile": [
            {
                "normalized_unit": item.get("normalized_unit"),
                "dimension": item.get("unit_dimension"),
            }
            for item in profile.get("measurement_normalizations", [])
        ],
        "hardware_profile": profile,
    }
    analysis_routing = route_analysis(routing_profile)
    selected_definitions = [
        definition
        for definition in _DEFINITIONS
        if selected_analyzer_ids is None
        or definition.analyzer_id in selected_analyzer_ids
    ]
    if selected_analyzer_ids is not None:
        known_ids = {item.analyzer_id for item in _DEFINITIONS}
        unknown_ids = selected_analyzer_ids - known_ids
        if unknown_ids:
            raise ValueError(
                "Unknown specialized hardware analyzer IDs: "
                f"{sorted(unknown_ids)}"
            )
    execution: dict[str, Any] | None = None
    if selected_analyzer_ids is None:
        analyzers = [
            _analyze_one(dataframe, definition, profile)
            for definition in selected_definitions
        ]
    else:
        source_fingerprint = dataframe.attrs.get("source_sha256")
        if not source_fingerprint:
            serialized = dataframe.to_json(
                orient="split",
                date_format="iso",
                default_handler=str,
            )
            source_fingerprint = hashlib.sha256(
                serialized.encode("utf-8")
            ).hexdigest()
        source_fingerprint = str(source_fingerprint)
        analyzer_ids = [
            definition.analyzer_id
            for definition in selected_definitions
        ]
        graph = ExecutionGraph(tuple(
            ExecutionNode(
                node_id=definition.analyzer_id,
                stage="analyzer",
                analyzer_id=definition.analyzer_id,
            )
            for definition in selected_definitions
        ))
        context = ExecutionContext.create(
            source_fingerprint=source_fingerprint,
            plan_version=(
                "specialized-hardware-1.3.0|"
                + "|".join(
                    f"{item.analyzer_id}:{item.version}:{item.rule_version}"
                    for item in selected_definitions
                )
            ),
            analyzer_ids=analyzer_ids,
        )
        runners = {
            definition.analyzer_id: (
                lambda context, analyzer=definition: _run_scheduled_analyzer(
                    context,
                    dataframe,
                    analyzer,
                    profile,
                )
            )
            for definition in selected_definitions
        }
        scheduled = ExecutionScheduler().execute(graph, runners, context)
        analyzers = [
            scheduled["results"][definition.analyzer_id]
            for definition in selected_definitions
            if definition.analyzer_id in scheduled["results"]
        ]
        execution = scheduled["execution"]

    result = {
        "schema_version": "1.0.0",
        "orchestrator_id": "specialized_hardware_analysis",
        "orchestrator_version": "1.3.0",
        "output_schema_id": _OUTPUT_SCHEMA["$id"],
        "status": (
            "completed"
            if any(item["status"] == "completed" for item in analyzers)
            else "failed"
            if execution and execution["status"] == "failed"
            else "insufficient_data"
        ),
        "analyzer_count": len(analyzers),
        "selected_analyzer_count": len(selected_definitions),
        "executed_analyzer_ids": [
            item["analyzer_id"] for item in analyzers
        ],
        "analysis_routing": analysis_routing,
        "completed_count": sum(
            analyzer["status"] == "completed"
            for analyzer in analyzers
        ),
        "insufficient_data_count": sum(
            analyzer["status"] == "insufficient_data"
            for analyzer in analyzers
        ),
        "analyzer_versions": {
            analyzer["analyzer_id"]: analyzer["analyzer_version"]
            for analyzer in analyzers
        },
        "analyzer_rule_versions": {
            analyzer["analyzer_id"]: analyzer["rule_version"]
            for analyzer in analyzers
        },
        "analyzers": analyzers,
    }
    if execution is not None:
        result["execution"] = execution
        result["failed_count"] = sum(
            item["status"] == "failed"
            for item in execution["nodes"]
        )
    return result


def _run_scheduled_analyzer(
    context: ExecutionContext,
    dataframe: pd.DataFrame,
    definition: AnalyzerDefinition,
    profile: dict[str, Any],
) -> dict[str, Any]:
    _LOGGER.debug(
        "Running specialized analyzer %s in execution %s",
        definition.analyzer_id,
        context.execution_id,
    )
    return _analyze_one(dataframe, definition, profile)
