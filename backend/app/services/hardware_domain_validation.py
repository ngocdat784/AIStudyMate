from __future__ import annotations

import math
import re
from typing import Any

import pandas as pd


_BUS_ATTRIBUTE_RULES = {
    "pci_vendor_id": "pci_identifier",
    "pci_device_id": "pci_identifier",
    "pci.bdf": "pci_address",
    "pci.class_code": "hex_identifier",
    "pci.subsystem_vendor_id": "pci_identifier",
    "pci.subsystem_device_id": "pci_identifier",
    "pcie.generation": "pcie_generation",
    "pcie.lane_width": "lane_width",
    "pcie.max_lane_width": "lane_width",
    "pcie.negotiated_lane_width": "lane_width",
    "nvme.namespace_count_reported": "non_negative_integer",
    "usb.version": "usb_protocol_version",
    "sd.bus_width": "positive_integer",
    "sdio.bus_width": "positive_integer",
    "sdio.function_count": "non_negative_integer",
    "sdio.function_number": "non_negative_integer",
}
_VERSION_FAMILIES = {
    "pcie.generation": ("pcie", "pci express"),
    "usb.version": ("usb",),
    "thunderbolt.generation": ("thunderbolt",),
    "sata.revision": ("sata",),
    "nvme.version": ("nvme",),
    "nvme.mi.version": ("nvme-mi", "nvme mi"),
}
_PROTOCOL_MARKERS = (
    "pci express", "thunderbolt", "nvme-mi", "nvme mi", "sdio", "sd card",
    "pcie", "usb", "sata", "sas", "nvme",
)
_STORAGE_NUMERIC_FIELDS = {
    "storage.power_on_hours",
    "storage.power_cycles",
    "storage.host_reads",
    "storage.host_writes",
    "storage.percentage_used",
    "storage.available_spare",
    "storage.media_errors",
    "storage.unsafe_shutdowns",
    "storage.reallocated_sectors",
    "storage.pending_sectors",
    "storage.tbw",
    "storage.iops",
    "storage.read_latency",
    "storage.write_latency",
}
_STORAGE_INTEGER_FIELDS = {
    "storage.power_cycles",
    "storage.media_errors",
    "storage.unsafe_shutdowns",
    "storage.reallocated_sectors",
    "storage.pending_sectors",
}
_STORAGE_NUMBER_PATTERN = re.compile(
    r"^\s*([+]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+))\s*([A-Za-zµμ%/ ]*)$"
)
_POWER_THERMAL_NUMBER_PATTERN = re.compile(
    r"^\s*([+-]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+))\s*"
    r"([A-Za-zµμμ°%/ ]*)$"
)
_POWER_THERMAL_FIELD_UNITS = {
    "power_thermal.input_voltage": {"", "v", "volt", "volts", "mv", "kv"},
    "power_thermal.output_voltage": {"", "v", "volt", "volts", "mv", "kv"},
    "power_thermal.output_current": {"", "a", "amp", "amps", "ma"},
    "power_thermal.output_power": {"", "w", "watt", "watts", "mw", "kw"},
    "power_thermal.power_consumption": {"", "w", "watt", "watts", "mw", "kw"},
    "power_thermal.energy": {
        "", "wh", "kwh", "mwh", "j", "kj", "joule", "joules",
    },
    "power_thermal.temperature": {
        "", "c", "°c", "degc", "deg c", "celsius", "degree c",
        "degrees c", "f", "°f", "degf", "deg f", "fahrenheit",
    },
    "power_thermal.cpu_temperature": {
        "", "c", "°c", "degc", "deg c", "celsius", "degree c",
        "degrees c", "f", "°f", "degf", "deg f", "fahrenheit",
    },
    "power_thermal.gpu_temperature": {
        "", "c", "°c", "degc", "deg c", "celsius", "degree c",
        "degrees c", "f", "°f", "degf", "deg f", "fahrenheit",
    },
    "power_thermal.vram_temperature": {
        "", "c", "°c", "degc", "deg c", "celsius", "degree c",
        "degrees c", "f", "°f", "degf", "deg f", "fahrenheit",
    },
    "power_thermal.vrm_temperature": {
        "", "c", "°c", "degc", "deg c", "celsius", "degree c",
        "degrees c", "f", "°f", "degf", "deg f", "fahrenheit",
    },
    "power_thermal.ambient_temperature": {
        "", "c", "°c", "degc", "deg c", "celsius", "degree c",
        "degrees c", "f", "°f", "degf", "deg f", "fahrenheit",
    },
    "power_thermal.thermal_trip_point": {
        "", "c", "°c", "degc", "deg c", "celsius", "degree c",
        "degrees c", "f", "°f", "degf", "deg f", "fahrenheit",
    },
    "power_thermal.humidity": {"", "%", "%rh", "rh", "percent", "percentage"},
    "power_thermal.fan_speed": {
        "", "rpm", "revolutions per minute",
    },
    "power_thermal.pump_speed": {
        "", "rpm", "revolutions per minute",
    },
    "power_thermal.power_limit": {"", "w", "watt", "watts", "mw", "kw"},
    "power_thermal.psu_efficiency": {"", "%", "percent", "percentage"},
    "power_thermal.power_factor": {"", "%", "pf", "power factor"},
}
_POWER_THERMAL_NUMERIC_FIELDS = set(_POWER_THERMAL_FIELD_UNITS)
_POWER_THERMAL_NON_NEGATIVE_FIELDS = _POWER_THERMAL_NUMERIC_FIELDS - {
    "power_thermal.power_factor",
    "power_thermal.temperature",
    "power_thermal.cpu_temperature",
    "power_thermal.gpu_temperature",
    "power_thermal.vram_temperature",
    "power_thermal.vrm_temperature",
    "power_thermal.ambient_temperature",
    "power_thermal.thermal_trip_point",
}
_POWER_THERMAL_BOOLEAN_FIELDS = {
    "power_thermal.thermal_throttling",
}


def _missing(value: Any) -> bool:
    if value is None or pd.isna(value):
        return True
    if isinstance(value, str):
        return value.strip().casefold() in {
            "", "-", "n/a", "na", "none", "null", "unknown",
        }
    return False


def _integer(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(numeric) or not numeric.is_integer():
        return None
    return int(numeric)


def normalize_lane_width(value: Any) -> int | None:
    if _missing(value):
        return None
    if isinstance(value, bool):
        return None
    text = str(value).strip().casefold()
    match = re.fullmatch(
        r"(?:x|lane(?:s)?\s*|width\s*)?([1-9][0-9]*)(?:\s*(?:lanes?|x))?",
        text,
    )
    if not match:
        return _integer(value)
    numeric = int(match.group(1))
    return numeric if numeric > 0 else None


def _valid_hex_identifier(value: Any) -> bool:
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return 0 <= value <= 0xFFFF
    if isinstance(value, float) and value.is_integer():
        return 0 <= value <= 0xFFFF
    text = str(value).strip().lower()
    if text.startswith("0x"):
        text = text[2:]
    return bool(re.fullmatch(r"[0-9a-f]{1,4}", text))


def _valid_pci_address(value: Any) -> bool:
    text = str(value).strip()
    return bool(
        re.fullmatch(
            r"(?:[0-9a-fA-F]{4}:)?[0-9a-fA-F]{2}:[0-9a-fA-F]{2}\.[0-7]",
            text,
        )
    )


def _value_is_valid(value: Any, rule: str) -> bool:
    if rule in {"pci_identifier", "hex_identifier"}:
        return _valid_hex_identifier(value)
    if rule == "pci_address":
        return _valid_pci_address(value)
    if rule == "pcie_generation":
        text = str(value).strip().casefold()
        match = re.fullmatch(
            r"(?:pcie\s*)?(?:generation\s*|gen\s*)?([1-9][0-9]*(?:\.[0-9]+)?)",
            text,
        )
        return match is not None
    if rule == "lane_width":
        return normalize_lane_width(value) is not None
    if rule == "usb_protocol_version":
        text = str(value).strip().casefold()
        if re.search(
            r"\b(?:usb\s*2(?:\.0)?|usb\s*3(?:\.[0-9])?(?:\s*gen\s*[12](?:x[12])?)?|"
            r"usb4|thunderbolt\s*[34])\b",
            text,
        ):
            return True
        return bool(re.fullmatch(
            r"(?:usb\s*3(?:\.2)?(?:\s*gen\s*[12](?:x[12])?)?|"
            r"usb4|thunderbolt\s*[34])",
            text,
        ))
    integer = _integer(value)
    if rule == "positive_integer":
        return integer is not None and integer > 0
    if rule == "non_negative_integer":
        return integer is not None and integer >= 0
    return True


def validate_bus_connectivity_data(
    sheets: list[tuple[str, pd.DataFrame, dict[str, str]]],
) -> dict[str, Any]:
    assessed_values = 0
    invalid_values: dict[str, int] = {}
    invalid_rows_by_sheet: dict[str, set[int]] = {}
    checks: list[dict[str, Any]] = []
    checked_fields: set[str] = set()
    invalid_fields_by_sheet: dict[str, dict[str, int]] = {}

    for sheet_name, dataframe, column_mapping in sheets:
        target_columns: dict[str, str] = {
            target.removeprefix("attributes."): source
            for source, target in column_mapping.items()
        }
        for attribute_id, rule in _BUS_ATTRIBUTE_RULES.items():
            source_column = target_columns.get(attribute_id)
            if source_column is None or source_column not in dataframe.columns:
                continue
            checked_fields.add(attribute_id)
            invalid_count = 0
            checked_values = 0
            for row_index, value in dataframe[source_column].items():
                if _missing(value):
                    continue
                checked_values += 1
                assessed_values += 1
                if not _value_is_valid(value, rule):
                    invalid_count += 1
                    invalid_rows_by_sheet.setdefault(sheet_name, set()).add(
                        int(row_index) + 1
                    )
            if invalid_count:
                invalid_values[f"{sheet_name}.{source_column}"] = invalid_count
                invalid_fields_by_sheet.setdefault(sheet_name, {})[
                    source_column
                ] = invalid_count
            checks.append({
                "field": attribute_id,
                "source_sheet": sheet_name,
                "source_column": source_column,
                "rule": rule,
                "checked_values": checked_values,
                "invalid_values": invalid_count,
                "status": (
                    "not_evaluated"
                    if checked_values == 0
                    else "warning" if invalid_count else "passed"
                ),
            })
        for attribute_id, expected_markers in _VERSION_FAMILIES.items():
            source_column = target_columns.get(attribute_id)
            if source_column is None or source_column not in dataframe.columns:
                continue
            checked_values = 0
            invalid_count = 0
            for row_index, value in dataframe[source_column].items():
                if _missing(value):
                    continue
                normalized = str(value).strip().casefold()
                if (
                    attribute_id == "usb.version"
                    and re.search(
                        r"\b(?:usb[\s_-]*c|type[\s_-]*c|thunderbolt)\b",
                        normalized,
                    )
                ):
                    continue
                explicit_markers = [
                    marker
                    for marker in _PROTOCOL_MARKERS
                    if re.search(rf"(?<!\w){re.escape(marker)}(?!\w)", normalized)
                ]
                if not explicit_markers:
                    continue
                explicit_marker = max(explicit_markers, key=len)
                checked_values += 1
                assessed_values += 1
                if explicit_marker not in expected_markers:
                    invalid_count += 1
                    invalid_rows_by_sheet.setdefault(sheet_name, set()).add(
                        int(row_index) + 1
                    )
            if checked_values:
                checked_fields.add(f"{attribute_id}.protocol_family")
                if invalid_count:
                    invalid_values[
                        f"{sheet_name}.{source_column}.protocol_family"
                    ] = invalid_count
                    invalid_fields_by_sheet.setdefault(sheet_name, {})[
                        f"{source_column}.protocol_family"
                    ] = invalid_count
                checks.append({
                    "field": f"{attribute_id}.protocol_family",
                    "source_sheet": sheet_name,
                    "source_column": source_column,
                    "rule": "explicit_protocol_marker_matches_mapped_family",
                    "checked_values": checked_values,
                    "invalid_values": invalid_count,
                    "status": "warning" if invalid_count else "passed",
                })
        m2_protocol_column = target_columns.get("pcie.m2.protocol")
        m2_version_column = target_columns.get("pcie.m2.protocol_version")
        if (
            m2_protocol_column in dataframe.columns
            and m2_version_column in dataframe.columns
        ):
            checked_values = 0
            invalid_count = 0
            for row_index, row in dataframe.iterrows():
                protocol = _clean_protocol_markers(row[m2_protocol_column])
                version = _clean_protocol_markers(row[m2_version_column])
                if not protocol or not version:
                    continue
                checked_values += 1
                assessed_values += 1
                if not protocol.intersection(version):
                    invalid_count += 1
                    invalid_rows_by_sheet.setdefault(sheet_name, set()).add(
                        int(row_index) + 1
                    )
            if checked_values:
                checked_fields.add("pcie.m2.protocol_version_consistency")
                if invalid_count:
                    invalid_values[
                        f"{sheet_name}.m2_protocol_version_mismatch"
                    ] = invalid_count
                    invalid_fields_by_sheet.setdefault(sheet_name, {})[
                        f"{m2_protocol_column}.protocol_version_consistency"
                    ] = invalid_count
                checks.append({
                    "field": "pcie.m2.protocol_version_consistency",
                    "source_sheet": sheet_name,
                    "source_column": (
                        f"{m2_protocol_column}, {m2_version_column}"
                    ),
                    "rule": "declared_protocol_matches_explicit_version_marker",
                    "checked_values": checked_values,
                    "invalid_values": invalid_count,
                    "status": "warning" if invalid_count else "passed",
                })

        max_column = target_columns.get("pcie.max_lane_width")
        negotiated_column = target_columns.get("pcie.negotiated_lane_width")
        if (
            max_column in dataframe.columns
            and negotiated_column in dataframe.columns
        ):
            checked_fields.add("pcie.max_vs_negotiated_lane_width")
            invalid_count = 0
            compared_values = 0
            for row_index, row in dataframe.iterrows():
                maximum = normalize_lane_width(row[max_column])
                negotiated = normalize_lane_width(row[negotiated_column])
                if maximum is None or negotiated is None:
                    continue
                compared_values += 1
                assessed_values += 1
                if negotiated > maximum:
                    invalid_count += 1
                    invalid_rows_by_sheet.setdefault(sheet_name, set()).add(
                        int(row_index) + 1
                    )
            if invalid_count:
                invalid_values[
                    f"{sheet_name}.negotiated_lane_width_gt_max"
                ] = invalid_count
                invalid_fields_by_sheet.setdefault(sheet_name, {})[
                    f"{negotiated_column}.gt_maximum"
                ] = invalid_count
            checks.append({
                "field": "pcie.max_vs_negotiated_lane_width",
                "source_sheet": sheet_name,
                "source_column": f"{max_column}, {negotiated_column}",
                "rule": "negotiated_not_greater_than_maximum",
                "checked_values": compared_values,
                "invalid_values": invalid_count,
                "status": (
                    "not_evaluated"
                    if compared_values == 0
                    else "warning" if invalid_count else "passed"
                ),
            })

    invalid_count = sum(invalid_values.values())
    invalid_rows_count = sum(
        len(rows) for rows in invalid_rows_by_sheet.values()
    )
    per_sheet = []
    for sheet_name in sorted({
        *invalid_rows_by_sheet,
        *invalid_fields_by_sheet,
    }):
        fields = dict(sorted(invalid_fields_by_sheet.get(sheet_name, {}).items()))
        per_sheet.append({
            "source_sheet": sheet_name,
            "invalid_rows": len(invalid_rows_by_sheet.get(sheet_name, set())),
            "invalid_values": sum(fields.values()),
            "invalid_fields": fields,
        })
    score = (
        round((assessed_values - invalid_count) / assessed_values * 100, 2)
        if assessed_values
        else None
    )
    return {
        "status": (
            "not_assessed"
            if not checked_fields
            else "warning" if invalid_count else "good"
        ),
        "quality_score": score,
        "scoring_basis": (
            "Valid values across explicitly mapped bus-identifier, address, "
            "integer-width, namespace-count, and lane-width consistency checks."
        ),
        "checked_fields": sorted(checked_fields),
        "assessed_values": assessed_values,
        "invalid_values_count": invalid_count,
        "invalid_values": invalid_values,
        "invalid_rows": invalid_rows_count,
        "invalid_rows_count": invalid_rows_count,
        "invalid_fields_by_sheet": invalid_fields_by_sheet,
        "per_sheet": per_sheet,
        "invalid_rows_by_sheet": {
            name: sorted(rows)
            for name, rows in sorted(invalid_rows_by_sheet.items())
        },
        "checks": checks,
    }


def validate_memory_data(
    sheets: list[tuple[str, pd.DataFrame, dict[str, str]]],
) -> dict[str, Any]:
    integer_fields = {
        "memory.module_count",
        "memory.cas_latency",
        "memory.rank",
    }
    unit_fields = {
        "memory_capacity",
        "memory.data_rate",
        "memory.frequency",
        "memory.voltage",
    }
    checked_fields: set[str] = set()
    invalid_values: dict[str, int] = {}
    invalid_rows_by_sheet: dict[str, set[int]] = {}
    invalid_fields_by_sheet: dict[str, dict[str, int]] = {}
    checks: list[dict[str, Any]] = []
    assessed_values = 0
    invalid_count = 0

    for sheet_name, dataframe, column_mapping in sheets:
        target_columns = {
            target.removeprefix("attributes."): source
            for source, target in column_mapping.items()
        }
        for attribute_id in sorted(integer_fields | unit_fields):
            source_column = target_columns.get(attribute_id)
            if source_column is None or source_column not in dataframe.columns:
                continue
            checked_fields.add(attribute_id)
            checked_values = 0
            sheet_invalid = 0
            for row_index, value in dataframe[source_column].items():
                if _missing(value):
                    continue
                checked_values += 1
                assessed_values += 1
                valid = True
                text = str(value).strip()
                if attribute_id in integer_fields:
                    number = _normalize_cpu_number(value)
                    valid = (
                        number is not None
                        and number.is_integer()
                        and number >= 0
                    )
                elif attribute_id == "memory.data_rate":
                    valid = bool(
                        re.search(r"(?:mt/s|gb/s|gt/s)", text, re.I)
                        and _normalize_cpu_number(value) is not None
                    )
                elif attribute_id == "memory.frequency":
                    valid = bool(
                        re.search(r"mhz", text, re.I)
                        and _normalize_cpu_number(value) is not None
                    )
                elif attribute_id == "memory_capacity":
                    valid = bool(
                        re.search(r"(?:gb|mb|tb|gib|mib)", text, re.I)
                        and _normalize_cpu_number(value) is not None
                    )
                elif attribute_id == "memory.voltage":
                    valid = bool(
                        re.search(r"(?:v|volt)", text, re.I)
                        and _normalize_cpu_number(value) is not None
                    )
                if not valid:
                    sheet_invalid += 1
                    invalid_count += 1
                    invalid_rows_by_sheet.setdefault(sheet_name, set()).add(
                        int(row_index) + 1
                    )
                    invalid_fields_by_sheet.setdefault(sheet_name, {})[
                        source_column
                    ] = (
                        invalid_fields_by_sheet
                        .get(sheet_name, {})
                        .get(source_column, 0)
                        + 1
                    )
            if sheet_invalid:
                invalid_values[f"{sheet_name}.{source_column}"] = sheet_invalid
            checks.append({
                "field": attribute_id,
                "source_sheet": sheet_name,
                "source_column": source_column,
                "rule": (
                    "mhz_is_clock_not_data_rate"
                    if attribute_id == "memory.frequency"
                    else "memory_unit_value"
                ),
                "checked_values": checked_values,
                "invalid_values": sheet_invalid,
                "status": (
                    "not_evaluated"
                    if checked_values == 0
                    else "warning" if sheet_invalid else "passed"
                ),
            })

    invalid_rows_count = sum(
        len(rows) for rows in invalid_rows_by_sheet.values()
    )
    per_sheet = [
        {
            "source_sheet": sheet_name,
            "invalid_rows": len(invalid_rows_by_sheet.get(sheet_name, set())),
            "invalid_values": sum(fields.values()),
            "invalid_fields": fields,
        }
        for sheet_name, fields in sorted(invalid_fields_by_sheet.items())
    ]
    score = (
        round(
            (assessed_values - invalid_count) / assessed_values * 100,
            2,
        )
        if assessed_values
        else None
    )
    return {
        "status": (
            "not_assessed"
            if not checked_fields
            else "warning" if invalid_count else "good"
        ),
        "quality_score": score,
        "scoring_basis": (
            "Valid memory counts, capacities, explicit MT/s or MHz units, "
            "CAS latency, ranks, channels, and voltage values."
        ),
        "checked_fields": sorted(checked_fields),
        "assessed_values": assessed_values,
        "invalid_values_count": invalid_count,
        "invalid_values": invalid_values,
        "invalid_rows": invalid_rows_count,
        "invalid_rows_count": invalid_rows_count,
        "invalid_fields_by_sheet": invalid_fields_by_sheet,
        "invalid_rows_by_sheet": {
            name: sorted(rows)
            for name, rows in sorted(invalid_rows_by_sheet.items())
        },
        "per_sheet": per_sheet,
        "checks": checks,
    }


def _storage_measurement(
    value: Any,
    field: str,
    source_column: str,
) -> float | None:
    if _missing(value) or isinstance(value, bool):
        return None
    match = _STORAGE_NUMBER_PATTERN.fullmatch(str(value))
    if match is None:
        return None
    number = float(match.group(1).replace(",", ""))
    if not math.isfinite(number):
        return None
    unit = re.sub(r"\s+", "", match.group(2).casefold())
    allowed_units = {
        "storage.power_on_hours": {
            "", "h", "hr", "hrs", "hour", "hours",
        },
        "storage.power_cycles": {"", "cycle", "cycles", "count", "counts"},
        "storage.host_reads": {
            "", "b", "byte", "bytes", "kb", "mb", "gb", "tb", "pb",
            "kib", "mib", "gib", "tib", "pib",
        },
        "storage.host_writes": {
            "", "b", "byte", "bytes", "kb", "mb", "gb", "tb", "pb",
            "kib", "mib", "gib", "tib", "pib",
        },
        "storage.percentage_used": {"", "%", "percent", "percentage"},
        "storage.available_spare": {"", "%", "percent", "percentage"},
        "storage.media_errors": {"", "error", "errors", "count", "counts"},
        "storage.unsafe_shutdowns": {
            "", "shutdown", "shutdowns", "count", "counts",
        },
        "storage.reallocated_sectors": {
            "", "sector", "sectors", "count", "counts",
        },
        "storage.pending_sectors": {
            "", "sector", "sectors", "count", "counts",
        },
        "storage.tbw": {"", "tb", "terabyte", "terabytes"},
        "storage.iops": {"", "iops", "op/s", "ops/s", "1/s"},
        "storage.read_latency": {
            "", "ns", "nanosecond", "nanoseconds", "us", "µs", "μs",
            "microsecond", "microseconds", "ms", "millisecond",
            "milliseconds", "s", "sec", "second", "seconds",
        },
        "storage.write_latency": {
            "", "ns", "nanosecond", "nanoseconds", "us", "µs", "μs",
            "microsecond", "microseconds", "ms", "millisecond",
            "milliseconds", "s", "sec", "second", "seconds",
        },
    }
    if unit not in allowed_units[field]:
        return None
    if number < 0:
        return None
    if field in _STORAGE_INTEGER_FIELDS and not number.is_integer():
        return None
    if field == "storage.available_spare" and number > 100:
        return None
    if field in {"storage.read_latency", "storage.write_latency"} and not unit:
        header_has_unit = bool(
            re.search(r"\((?:ns|us|µs|μs|ms|s)\)\s*$", source_column, re.I)
        )
        if not header_has_unit:
            return None
    return number


def _power_thermal_measurement(
    value: Any,
    field: str,
    source_column: str,
    row_unit: Any = None,
) -> float | None:
    if _missing(value) or isinstance(value, bool):
        return None
    match = _POWER_THERMAL_NUMBER_PATTERN.fullmatch(str(value))
    if match is None:
        return None
    number = float(match.group(1).replace(",", ""))
    if not math.isfinite(number):
        return None
    value_unit = re.sub(r"\s+", " ", match.group(2).casefold()).strip()
    header_unit = re.search(r"\(([^()]*)\)\s*$", source_column)
    declared_unit = (
        str(row_unit).strip().casefold()
        if row_unit is not None and not _missing(row_unit)
        else header_unit.group(1).strip().casefold()
        if header_unit
        else ""
    )
    unit = value_unit or declared_unit
    if value_unit and declared_unit:
        normalized_value_unit = _canonical_measurement_unit(value_unit)
        normalized_declared_unit = _canonical_measurement_unit(declared_unit)
        if normalized_value_unit != normalized_declared_unit:
            return None
    if unit not in _POWER_THERMAL_FIELD_UNITS[field]:
        return None
    if field in _POWER_THERMAL_NON_NEGATIVE_FIELDS and number < 0:
        return None
    if field == "power_thermal.humidity" and number > 100:
        return None
    if field == "power_thermal.psu_efficiency" and number > 100:
        return None
    if field == "power_thermal.power_factor":
        upper_bound = 100 if unit == "%" else 1
        if not 0 <= number <= upper_bound:
            return None
    return number


def _canonical_measurement_unit(unit: str) -> str:
    normalized = re.sub(r"\s+", " ", unit.casefold()).strip()
    normalized = normalized.replace("° ", "°")
    return {
        "c": "°c",
        "f": "°f",
        "volt": "v",
        "volts": "v",
        "amp": "a",
        "amps": "a",
        "watt": "w",
        "watts": "w",
        "degree c": "°c",
        "degrees c": "°c",
        "deg c": "°c",
        "degc": "°c",
        "celsius": "°c",
        "degree f": "°f",
        "degrees f": "°f",
        "deg f": "°f",
        "degf": "°f",
        "fahrenheit": "°f",
        "rh": "%rh",
        "percent": "%",
        "percentage": "%",
        "revolutions per minute": "rpm",
    }.get(normalized, normalized)


def _valid_boolean_measurement(value: Any) -> bool:
    if isinstance(value, bool):
        return True
    return str(value).strip().casefold() in {
        "0", "1", "true", "false", "yes", "no", "on", "off",
        "enabled", "disabled", "active", "inactive",
    }


def validate_power_thermal_data(
    sheets: list[tuple[str, pd.DataFrame, dict[str, str]]],
) -> dict[str, Any]:
    checked_fields: set[str] = set()
    invalid_values: dict[str, int] = {}
    invalid_rows_by_sheet: dict[str, set[int]] = {}
    invalid_fields_by_sheet: dict[str, dict[str, int]] = {}
    checks: list[dict[str, Any]] = []
    assessed_values = 0
    invalid_count = 0

    for sheet_name, dataframe, column_mapping in sheets:
        target_columns = {
            target.removeprefix("attributes."): source
            for source, target in column_mapping.items()
        }
        row_unit_column = next(
            (
                str(column)
                for column in dataframe.columns
                if re.sub(r"[\W]+", "_", str(column).strip().casefold())
                .strip("_")
                in {"unit", "units", "reading_unit", "reading_units"}
            ),
            None,
        )
        if sum(
            field in target_columns
            for field in _POWER_THERMAL_NUMERIC_FIELDS
        ) != 1:
            row_unit_column = None
        fields = (
            _POWER_THERMAL_NUMERIC_FIELDS
            | _POWER_THERMAL_BOOLEAN_FIELDS
        )
        for field in sorted(fields):
            source_column = target_columns.get(field)
            if source_column is None or source_column not in dataframe.columns:
                continue
            checked_fields.add(field)
            sheet_invalid = 0
            checked_values = 0
            for row_index, value in dataframe[source_column].items():
                if _missing(value):
                    continue
                checked_values += 1
                assessed_values += 1
                row_unit = (
                    dataframe.at[row_index, row_unit_column]
                    if row_unit_column is not None
                    else None
                )
                valid = (
                    _valid_boolean_measurement(value)
                    if field in _POWER_THERMAL_BOOLEAN_FIELDS
                    else _power_thermal_measurement(
                        value,
                        field,
                        source_column,
                        row_unit,
                    ) is not None
                )
                if not valid:
                    sheet_invalid += 1
                    invalid_count += 1
                    invalid_rows_by_sheet.setdefault(sheet_name, set()).add(
                        int(row_index) + 1
                    )
                    field_counts = invalid_fields_by_sheet.setdefault(
                        sheet_name,
                        {},
                    )
                    field_counts[source_column] = (
                        field_counts.get(source_column, 0) + 1
                    )
            if sheet_invalid:
                invalid_values[f"{sheet_name}.{source_column}"] = sheet_invalid
            if field in _POWER_THERMAL_BOOLEAN_FIELDS:
                rule = "boolean_status"
            elif field in {
                "power_thermal.humidity",
                "power_thermal.psu_efficiency",
                "power_thermal.power_factor",
            }:
                rule = "bounded_percentage_or_ratio"
            else:
                rule = "finite_non_negative_measurement_with_compatible_unit"
            checks.append({
                "field": field,
                "source_sheet": sheet_name,
                "source_column": source_column,
                "rule": rule,
                "checked_values": checked_values,
                "invalid_values": sheet_invalid,
                "status": (
                    "not_evaluated"
                    if checked_values == 0
                    else "warning" if sheet_invalid else "passed"
                ),
            })

    invalid_rows_count = sum(
        len(rows) for rows in invalid_rows_by_sheet.values()
    )
    per_sheet = [
        {
            "source_sheet": sheet_name,
            "invalid_rows": len(invalid_rows_by_sheet.get(sheet_name, set())),
            "invalid_values": sum(fields.values()),
            "invalid_fields": fields,
        }
        for sheet_name, fields in sorted(invalid_fields_by_sheet.items())
    ]
    return {
        "status": (
            "not_assessed"
            if not assessed_values
            else "warning" if invalid_count else "good"
        ),
        "quality_score": (
            round((assessed_values - invalid_count) / assessed_values * 100, 2)
            if assessed_values
            else None
        ),
        "scoring_basis": (
            "Finite power, thermal, and environmental measurements with "
            "compatible source units, bounded humidity/efficiency/power "
            "factor values, and recognized throttling states."
        ),
        "checked_fields": sorted(checked_fields),
        "assessed_values": assessed_values,
        "invalid_values_count": invalid_count,
        "invalid_values": invalid_values,
        "invalid_rows": invalid_rows_count,
        "invalid_rows_count": invalid_rows_count,
        "invalid_fields_by_sheet": invalid_fields_by_sheet,
        "invalid_rows_by_sheet": {
            name: sorted(rows)
            for name, rows in sorted(invalid_rows_by_sheet.items())
        },
        "per_sheet": per_sheet,
        "checks": checks,
    }


def validate_storage_reliability_data(
    sheets: list[tuple[str, pd.DataFrame, dict[str, str]]],
) -> dict[str, Any]:
    checked_fields: set[str] = set()
    invalid_values: dict[str, int] = {}
    invalid_rows_by_sheet: dict[str, set[int]] = {}
    invalid_fields_by_sheet: dict[str, dict[str, int]] = {}
    checks: list[dict[str, Any]] = []
    assessed_values = 0
    invalid_count = 0

    for sheet_name, dataframe, column_mapping in sheets:
        target_columns = {
            target.removeprefix("attributes."): source
            for source, target in column_mapping.items()
        }
        for field in sorted(_STORAGE_NUMERIC_FIELDS):
            source_column = target_columns.get(field)
            if source_column is None or source_column not in dataframe.columns:
                continue
            checked_fields.add(field)
            checked_values = 0
            sheet_invalid = 0
            for row_index, value in dataframe[source_column].items():
                if _missing(value):
                    continue
                checked_values += 1
                assessed_values += 1
                if _storage_measurement(value, field, source_column) is None:
                    sheet_invalid += 1
                    invalid_count += 1
                    invalid_rows_by_sheet.setdefault(sheet_name, set()).add(
                        int(row_index) + 1
                    )
                    field_counts = invalid_fields_by_sheet.setdefault(
                        sheet_name, {}
                    )
                    field_counts[source_column] = (
                        field_counts.get(source_column, 0) + 1
                    )
            if sheet_invalid:
                invalid_values[f"{sheet_name}.{source_column}"] = sheet_invalid
            checks.append({
                "field": field,
                "source_sheet": sheet_name,
                "source_column": source_column,
                "rule": (
                    "percentage_between_zero_and_100"
                    if field == "storage.available_spare"
                    else "non_negative_integer"
                    if field in _STORAGE_INTEGER_FIELDS
                    else "non_negative_value_with_compatible_unit"
                ),
                "checked_values": checked_values,
                "invalid_values": sheet_invalid,
                "status": (
                    "not_evaluated"
                    if checked_values == 0
                    else "warning" if sheet_invalid else "passed"
                ),
            })

    invalid_rows_count = sum(
        len(rows) for rows in invalid_rows_by_sheet.values()
    )
    per_sheet = [
        {
            "source_sheet": sheet_name,
            "invalid_rows": len(invalid_rows_by_sheet.get(sheet_name, set())),
            "invalid_values": sum(fields.values()),
            "invalid_fields": fields,
        }
        for sheet_name, fields in sorted(invalid_fields_by_sheet.items())
    ]
    return {
        "status": (
            "not_assessed"
            if not checked_fields
            else "warning" if invalid_count else "good"
        ),
        "quality_score": (
            round((assessed_values - invalid_count) / assessed_values * 100, 2)
            if assessed_values
            else None
        ),
        "scoring_basis": (
            "Non-negative storage reliability counters and measurements, "
            "bounded available-spare percentages, and explicit latency units."
        ),
        "checked_fields": sorted(checked_fields),
        "assessed_values": assessed_values,
        "invalid_values_count": invalid_count,
        "invalid_values": invalid_values,
        "invalid_rows": invalid_rows_count,
        "invalid_rows_count": invalid_rows_count,
        "invalid_fields_by_sheet": invalid_fields_by_sheet,
        "invalid_rows_by_sheet": {
            name: sorted(rows)
            for name, rows in sorted(invalid_rows_by_sheet.items())
        },
        "per_sheet": per_sheet,
        "checks": checks,
    }


def validate_gpu_graphics_data(
    sheets: list[tuple[str, pd.DataFrame, dict[str, str]]],
) -> dict[str, Any]:
    integer_fields = {
        "gpu.compute_units",
        "gpu.shader_cores",
        "gpu.cuda_cores",
        "gpu.tensor_cores",
        "gpu.rt_cores",
        "gpu.displayport.lanes",
    }
    numeric_percent_fields = {"gpu.utilization"}
    string_unit_fields = {
        "gpu.vram_capacity",
        "gpu.memory_bandwidth",
        "gpu.memory_bus_width",
        "gpu.clock",
        "gpu.power_limit",
        "gpu_temperature",
    }

    checked_fields: set[str] = set()
    invalid_values: dict[str, int] = {}
    invalid_rows_by_sheet: dict[str, set[int]] = {}
    invalid_fields_by_sheet: dict[str, dict[str, int]] = {}
    checks: list[dict[str, Any]] = []
    assessed_values = 0
    invalid_count = 0

    for sheet_name, dataframe, column_mapping in sheets:
        target_columns = {
            target.removeprefix("attributes."): source
            for source, target in column_mapping.items()
        }
        for attribute_id in sorted(
            integer_fields | numeric_percent_fields | string_unit_fields
        ):
            source_column = target_columns.get(attribute_id)
            if source_column is None or source_column not in dataframe.columns:
                continue
            checked_fields.add(attribute_id)
            checked_values = 0
            sheet_invalid = 0
            for row_index, value in dataframe[source_column].items():
                if _missing(value):
                    continue
                checked_values += 1
                assessed_values += 1
                valid = True
                if attribute_id in integer_fields:
                    number = _normalize_cpu_number(value)
                    valid = (
                        number is not None
                        and number.is_integer()
                        and number > 0
                    )
                elif attribute_id in numeric_percent_fields:
                    number = _normalize_cpu_number(value)
                    valid = number is not None and 0 <= number <= 100
                else:
                    valid = bool(
                        re.search(
                            r"(?:gb|mb|tb|ghz|mhz|mhz/s|gb/s|gbps|w|c|°c|bit)",
                            str(value),
                            re.I,
                        )
                        or _normalize_cpu_number(value) is not None
                    )
                if not valid:
                    sheet_invalid += 1
                    invalid_count += 1
                    invalid_rows_by_sheet.setdefault(sheet_name, set()).add(
                        int(row_index) + 1
                    )
                    invalid_fields_by_sheet.setdefault(sheet_name, {})[
                        source_column
                    ] = (
                        invalid_fields_by_sheet
                        .get(sheet_name, {})
                        .get(source_column, 0)
                        + 1
                    )
            if sheet_invalid:
                invalid_values[f"{sheet_name}.{source_column}"] = sheet_invalid
            checks.append({
                "field": attribute_id,
                "source_sheet": sheet_name,
                "source_column": source_column,
                "rule": "gpu_graphics_domain_value",
                "checked_values": checked_values,
                "invalid_values": sheet_invalid,
                "status": (
                    "not_evaluated"
                    if checked_values == 0
                    else "warning" if sheet_invalid else "passed"
                ),
            })

    invalid_rows_count = sum(
        len(rows) for rows in invalid_rows_by_sheet.values()
    )
    per_sheet = [
        {
            "source_sheet": sheet_name,
            "invalid_rows": len(invalid_rows_by_sheet.get(sheet_name, set())),
            "invalid_values": sum(fields.values()),
            "invalid_fields": fields,
        }
        for sheet_name, fields in sorted(invalid_fields_by_sheet.items())
    ]
    score = (
        round(
            (assessed_values - invalid_count) / assessed_values * 100,
            2,
        )
        if assessed_values
        else None
    )
    return {
        "status": (
            "not_assessed"
            if not checked_fields
            else "warning" if invalid_count else "good"
        ),
        "quality_score": score,
        "scoring_basis": (
            "Valid GPU architecture counts, utilization percentages, VRAM and "
            "memory units, clocks, power limits, temperatures, and display lanes."
        ),
        "checked_fields": sorted(checked_fields),
        "assessed_values": assessed_values,
        "invalid_values_count": invalid_count,
        "invalid_values": invalid_values,
        "invalid_rows": invalid_rows_count,
        "invalid_rows_count": invalid_rows_count,
        "invalid_fields_by_sheet": invalid_fields_by_sheet,
        "invalid_rows_by_sheet": {
            name: sorted(rows)
            for name, rows in sorted(invalid_rows_by_sheet.items())
        },
        "per_sheet": per_sheet,
        "checks": checks,
    }


def _clean_protocol_markers(value: Any) -> set[str]:
    if _missing(value):
        return set()
    normalized = str(value).strip().casefold()
    markers = {
        marker
        for marker in _PROTOCOL_MARKERS
        if re.search(rf"(?<!\w){re.escape(marker)}(?!\w)", normalized)
    }
    if "nvme-mi" in markers or "nvme mi" in markers:
        markers.discard("nvme")
    return markers


def _normalize_cpu_number(value: Any) -> float | None:
    if _missing(value):
        return None
    if isinstance(value, bool):
        return None
    text = str(value).strip().casefold()
    match = re.search(r"([0-9]+(?:\.[0-9]+)?)", text)
    if not match:
        return None
    number = float(match.group(1))
    return number if math.isfinite(number) else None


def validate_cpu_processor_data(
    sheets: list[tuple[str, pd.DataFrame, dict[str, str]]],
) -> dict[str, Any]:
    cpu_integer_fields = {
        "cpu_core_count",
        "cpu.threads",
        "cpu.numa_nodes",
    }
    cpu_nonnegative_fields = {
        "cpu.cpuid.family",
        "cpu.cpuid.model",
        "cpu.cpuid.stepping",
    }
    checked_fields: set[str] = set()
    invalid_values: dict[str, int] = {}
    invalid_rows_by_sheet: dict[str, set[int]] = {}
    invalid_fields_by_sheet: dict[str, dict[str, int]] = {}
    checks: list[dict[str, Any]] = []
    assessed_values = 0
    invalid_count = 0

    for sheet_name, dataframe, column_mapping in sheets:
        target_columns = {
            target.removeprefix("attributes."): source
            for source, target in column_mapping.items()
        }
        for attribute_id in sorted(
            cpu_integer_fields
            | cpu_nonnegative_fields
            | {
                "cpu.base_frequency",
                "cpu.boost_frequency",
                "cpu.tdp",
                "cpu.package_power",
                "cpu.thermal_limit",
                "cpu.cache_l1",
                "cpu.cache_l2",
                "cpu.cache_l3",
                "cpu.spec_score",
                "cpu.spec_run_count",
            }
        ):
            source_column = target_columns.get(attribute_id)
            if source_column is None or source_column not in dataframe.columns:
                continue
            checked_fields.add(attribute_id)
            sheet_checked = 0
            sheet_invalid = 0
            for row_index, value in dataframe[source_column].items():
                if _missing(value):
                    continue
                sheet_checked += 1
                assessed_values += 1
                valid = True
                if attribute_id in cpu_integer_fields:
                    number = _normalize_cpu_number(value)
                    valid = number is not None and number.is_integer() and number > 0
                elif attribute_id in cpu_nonnegative_fields:
                    number = _normalize_cpu_number(value)
                    valid = number is not None and number.is_integer() and number >= 0
                elif attribute_id in {
                    "cpu.base_frequency",
                    "cpu.boost_frequency",
                }:
                    valid = bool(
                        re.search(r"(?:ghz|mhz)", str(value).strip(), re.I)
                        and _normalize_cpu_number(value) is not None
                    )
                elif attribute_id in {
                    "cpu.tdp",
                    "cpu.package_power",
                    "cpu.thermal_limit",
                }:
                    valid = (
                        _normalize_cpu_number(value) is not None
                        and bool(re.search(r"(?:w|c|°c|cel|degc)", str(value), re.I))
                    )
                elif attribute_id in {
                    "cpu.cache_l1",
                    "cpu.cache_l2",
                    "cpu.cache_l3",
                }:
                    valid = (
                        _normalize_cpu_number(value) is not None
                        and bool(re.search(r"(?:kb|mb|kib|mib|byte)", str(value), re.I))
                    )
                elif attribute_id == "cpu.spec_score":
                    number = _normalize_cpu_number(value)
                    valid = number is not None and number >= 0
                elif attribute_id == "cpu.spec_run_count":
                    number = _normalize_cpu_number(value)
                    valid = number is not None and number.is_integer() and number > 0
                if not valid:
                    sheet_invalid += 1
                    invalid_count += 1
                    invalid_rows_by_sheet.setdefault(sheet_name, set()).add(
                        int(row_index) + 1
                    )
                    invalid_fields_by_sheet.setdefault(sheet_name, {})[
                        source_column
                    ] = (
                        invalid_fields_by_sheet
                        .get(sheet_name, {})
                        .get(source_column, 0)
                        + 1
                    )
            if sheet_invalid:
                invalid_values[f"{sheet_name}.{source_column}"] = sheet_invalid
            checks.append({
                "field": attribute_id,
                "source_sheet": sheet_name,
                "source_column": source_column,
                "rule": "cpu_processor_domain_value",
                "checked_values": sheet_checked,
                "invalid_values": sheet_invalid,
                "status": (
                    "not_evaluated"
                    if sheet_checked == 0
                    else "warning" if sheet_invalid else "passed"
                ),
            })

    invalid_rows_count = sum(
        len(rows) for rows in invalid_rows_by_sheet.values()
    )
    per_sheet = [
        {
            "source_sheet": sheet_name,
            "invalid_rows": len(invalid_rows_by_sheet.get(sheet_name, set())),
            "invalid_values": sum(fields.values()),
            "invalid_fields": fields,
        }
        for sheet_name, fields in sorted(invalid_fields_by_sheet.items())
    ]
    score = (
        round(
            (assessed_values - invalid_count) / assessed_values * 100,
            2,
        )
        if assessed_values
        else None
    )
    return {
        "status": (
            "not_assessed"
            if not checked_fields
            else "warning" if invalid_count else "good"
        ),
        "quality_score": score,
        "scoring_basis": (
            "Valid positive counts, frequencies, cache sizes, power/thermal "
            "values, CPUID fields, NUMA nodes, and SPEC CPU numeric fields."
        ),
        "checked_fields": sorted(checked_fields),
        "assessed_values": assessed_values,
        "invalid_values_count": invalid_count,
        "invalid_values": invalid_values,
        "invalid_rows": invalid_rows_count,
        "invalid_rows_count": invalid_rows_count,
        "invalid_fields_by_sheet": invalid_fields_by_sheet,
        "invalid_rows_by_sheet": {
            name: sorted(rows)
            for name, rows in sorted(invalid_rows_by_sheet.items())
        },
        "per_sheet": per_sheet,
        "checks": checks,
    }
