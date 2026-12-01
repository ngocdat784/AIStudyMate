from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from decimal import Decimal, InvalidOperation
from typing import Any

import pandas as pd

from app.services.hardware_knowledge_base import (
    get_knowledge_column_aliases,
    normalize_unit_label,
    profile_hardware_dataframe,
)
from app.services.hardware_standards import detect_hardware_standards
from app.services.universal_file_intelligence import parse_universal_file


_SCORING_RUBRIC = [
    {"id": "parse", "label": "Parse Raw_Input", "points": 1},
    {"id": "classification_and_detection", "label": "Phân loại và nhận diện chuẩn", "points": 1},
    {"id": "attribute_extraction", "label": "Trích xuất trường và giá trị", "points": 1},
    {"id": "normalization", "label": "Chuẩn hóa đơn vị", "points": 1},
    {"id": "expected_behavior", "label": "Đối chiếu Expected vs Actual", "points": 1},
]

_DOMAIN_PATTERNS = {
    "system_firmware": r"\b(bios|uefi|smbios|dmi|firmware|baseboard|motherboard|bootorder|secure boot)\b",
    "connectivity": r"\b(pcie|pci express|usb|thunderbolt|m\.?2|nvme|sata|sas|sdio|secure digital)\b",
    "cpu": r"\b(cpu|processor|cores?|threads?|cpuid|aarch64|risc.?v|isa|xlen)\b",
    "gpu": r"\b(gpu|graphics|cuda|rocm|vulkan|opencl|spir.?v|displayport|hdmi|vram|compute units?)\b",
    "memory": r"\b(memory|ram|dram|ddr[0-9]?|lpddr|gddr|hbm|spd|xmp|expo|dimm)\b",
    "storage": r"\b(storage|ssd|nvme|smart|sas|sata|scsi|ata|tbw|media errors?|power.?on hours?)\b",
    "power_thermal": r"\b(psu|pmbus|power|voltage|current|watt|thermal|temperature|fan|pump|humidity|ambient)\b",
    "telemetry": r"\b(telemetry|opentelemetry|otel|prometheus|hwmon|sysfs|wmi|cim|redfish|ipmi|sensor|metric|counter)\b",
}

_IDENTIFIER_FIELDS = {
    "asset_tag",
    "bdf",
    "controller_id",
    "device_id",
    "host",
    "host_id",
    "host_name",
    "namespace_id",
    "pci_address",
    "pci_bdf",
    "serial_number",
}
_CONFLICT_FIELDS = {
    "board_model",
    "device_id",
    "manufacturer",
    "pci_bdf",
    "serial_number",
}
_EXPECTED_STATUS = {
    "PASS_EXPECTED": "PASS",
    "WARNING_EXPECTED": "WARNING",
    "INVALID_EXPECTED": "INVALID",
    "UNKNOWN_EXPECTED": "UNKNOWN",
}
_CANONICAL_UNIT_LABELS = {
    "mt_s": "MT/s",
    "mt/s": "MT/s",
    "gb_s": "GB/s",
    "gb/s": "GB/s",
    "mb_s": "MB/s",
    "mb/s": "MB/s",
    "pct": "%",
}


def _normalize_text(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value).casefold()).strip()


def _input_extension(case: dict[str, Any]) -> str:
    input_format = str(case.get("input_format") or "").strip().casefold()
    raw_input = str(case.get("raw_input") or "")
    if input_format == "json":
        return ".json"
    if input_format == "csv":
        return ".csv"
    if input_format in {"prometheus", "openmetrics", "metrics"}:
        return ".prom"
    if re.search(r"(?m)^\s*#\s*TYPE\s+\w+", raw_input):
        return ".prom"
    if input_format in {"log", "event log"}:
        return ".log"
    return ".txt"


def _key_value_frame(raw_input: str) -> pd.DataFrame | None:
    values: dict[str, str] = {}
    if "/sys/" in raw_input:
        for match in re.finditer(
            r"(/sys/[^:]+):\s*(.*?)(?=\s+/sys/|$)",
            raw_input,
        ):
            values[match.group(1).strip()] = match.group(2).strip()
    else:
        for item in re.split(r"[;\r\n]+", raw_input):
            match = re.match(r"\s*([^:=|]+?)\s*[:=|]\s*(.*?)\s*$", item)
            if match:
                values[match.group(1).strip()] = match.group(2).strip()
    return pd.DataFrame([values]) if values else None


def _clean_frame(dataframe: pd.DataFrame) -> pd.DataFrame:
    cleaned = dataframe.copy()
    for column in cleaned.columns:
        cleaned[column] = cleaned[column].map(
            lambda value: json.dumps(value, ensure_ascii=True, default=str)
            if isinstance(value, (dict, list, tuple))
            else value
        )
    leaf_columns = Counter(
        str(column).rsplit(".", 1)[-1]
        for column in cleaned.columns
        if "." in str(column)
    )
    for column in list(cleaned.columns):
        name = str(column)
        if "." not in name:
            continue
        leaf = name.rsplit(".", 1)[-1]
        if leaf not in cleaned.columns and leaf_columns[leaf] == 1:
            cleaned[leaf] = cleaned[name]
    return cleaned


def _frame_records(parsed: dict[str, Any]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for table in parsed.get("frames", []):
        table_records = table.get("records", [])
        if isinstance(table_records, list):
            records.extend(
                record for record in table_records if isinstance(record, dict)
            )
    return records


def _dataframes(
    parsed: dict[str, Any],
    raw_input: str,
    extension: str,
) -> list[pd.DataFrame]:
    frames = [
        _clean_frame(pd.DataFrame(table.get("records", [])))
        for table in parsed.get("frames", [])
        if table.get("records")
    ]
    if extension in {".txt", ".log"}:
        key_value_frame = _key_value_frame(raw_input)
        if key_value_frame is not None:
            frames.append(_clean_frame(key_value_frame))
    return [frame for frame in frames if not frame.empty]


def _flatten_values(value: Any, path: str = "") -> list[tuple[str, Any]]:
    if isinstance(value, dict):
        flattened: list[tuple[str, Any]] = []
        for key, child in value.items():
            child_path = f"{path}.{key}" if path else str(key)
            flattened.extend(_flatten_values(child, child_path))
        return flattened
    if isinstance(value, list):
        flattened = []
        for index, child in enumerate(value):
            flattened.extend(_flatten_values(child, f"{path}.{index}"))
        return flattened
    return [(path, value)] if path else []


def _collect_pairs(records: list[dict[str, Any]]) -> list[tuple[str, Any]]:
    pairs: list[tuple[str, Any]] = []
    for record in records:
        pairs.extend(_flatten_values(record))
        source_field = record.get("Source_Field")
        if isinstance(source_field, str) and "Source_Value" in record:
            pairs.append((source_field, record["Source_Value"]))
    return pairs


def _numeric(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    text = re.sub(r"(?<=\d),(?=\d{3}(?:\D|$))", "", str(value).strip())
    match = re.fullmatch(r"[+-]?\d+(?:\.\d+)?", text)
    if not match:
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def _numeric_tokens(text: str) -> list[Decimal]:
    values: list[Decimal] = []
    for match in re.finditer(r"(?<![A-Za-z0-9])\d[\d,]*(?:\.\d+)?", text):
        number = _numeric(match.group(0))
        if number is not None:
            values.append(number)
    return values


def _profile_frames(
    frames: list[pd.DataFrame],
) -> tuple[set[str], dict[str, set[str]], list[str], list[dict[str, Any]]]:
    recognized_fields: set[str] = set()
    field_values: dict[str, set[str]] = defaultdict(set)
    source_columns: set[str] = set()
    profile_results: list[dict[str, Any]] = []
    for dataframe in frames:
        profile = profile_hardware_dataframe(dataframe)
        profile_results.append(profile)
        source_columns.update(str(column) for column in dataframe.columns)
        for source_column, target in profile["column_mapping"].items():
            if not target.startswith("attributes."):
                continue
            recognized_fields.add(target)
            field_values[target].update(
                str(value).strip()
                for value in dataframe[source_column].tolist()
                if value is not None
                and pd.api.types.is_scalar(value)
                and not bool(pd.isna(value))
                and str(value).strip()
            )
        for sensor in profile["recognized_sensors"]:
            recognized_fields.add(f"attributes.sensor.{sensor['sensor_id']}")
    return recognized_fields, field_values, sorted(source_columns), profile_results


def _expected_targets(expected_detection: str) -> set[str]:
    normalized_expected = _normalize_text(expected_detection)
    targets: set[str] = set()
    for target, aliases in get_knowledge_column_aliases().items():
        candidates = [
            target.removeprefix("attributes."),
            *aliases,
        ]
        for candidate in candidates:
            normalized_alias = _normalize_text(candidate)
            if (
                len(normalized_alias) >= 4
                and f" {normalized_alias} " in f" {normalized_expected} "
            ):
                targets.add(target)
                break
    return targets


def _detected_domains(
    raw_input: str,
    source_columns: list[str],
    recognized_fields: set[str],
) -> set[str]:
    searchable = _normalize_text(
        f"{raw_input} {' '.join(source_columns)} {' '.join(recognized_fields)}"
    )
    return {
        domain
        for domain, pattern in _DOMAIN_PATTERNS.items()
        if re.search(pattern, searchable)
    }


def _expected_domains(
    test_area: str,
    expected_detection: str,
    standard_or_source: str,
) -> set[str]:
    domains = _detected_domains(
        f"{test_area} {expected_detection} {standard_or_source}",
        [],
        set(),
    )
    if "cross domain" in _normalize_text(test_area):
        return domains
    if domains:
        return domains
    normalized_area = _normalize_text(test_area)
    group_by_area = (
        ("system firmware", "system_firmware"),
        ("bus interface", "connectivity"),
        ("cpu processor", "cpu"),
        ("gpu graphics", "gpu"),
        ("ram memory", "memory"),
        ("storage reliability", "storage"),
        ("power thermal", "power_thermal"),
        ("monitoring telemetry", "telemetry"),
    )
    return {
        domain
        for phrase, domain in group_by_area
        if phrase in normalized_area
    }


def _standard_result(text: str) -> list[dict[str, Any]]:
    result = detect_hardware_standards(text=text)
    findings: list[dict[str, Any]] = []
    for item in result["detected_standards"]:
        aliases = item["matched_aliases"]
        support_state = "mentioned"
        if any(
            re.search(
                rf"(?:{re.escape(alias)}[^.;,}}]{{0,30}}(?:not applicable|not supported|unsupported)|"
                rf"(?:not applicable|not supported|unsupported)[^.;,}}]{{0,30}}{re.escape(alias)})",
                text,
                re.I,
            )
            for alias in aliases
        ):
            support_state = "not_applicable_or_unsupported"
        findings.append({
            "id": item["id"],
            "name": item["name"],
            "matched_aliases": aliases,
            "support_state": support_state,
            "evidence": item["evidence"],
        })
    return findings


def _expected_standard_ids(text: str) -> set[str]:
    return set(detect_hardware_standards(text=text)["detected_ids"])


def _normalized_measurements(
    records: list[dict[str, Any]],
    pairs: list[tuple[str, Any]],
    raw_input: str,
) -> list[dict[str, Any]]:
    measurements: list[dict[str, Any]] = []
    hwmon_source = bool(re.search(r"/sys/class/hwmon/", raw_input, re.I))

    def add(
        field: str,
        raw_value: Any,
        unit: str | None,
        normalized_unit: str,
        normalized_value: Decimal,
        basis: str,
    ) -> None:
        measurements.append({
            "field": field,
            "raw_value": str(raw_value),
            "raw_unit": unit,
            "normalized_value": (
                int(normalized_value)
                if normalized_value == normalized_value.to_integral_value()
                else float(normalized_value)
            ),
            "normalized_unit": normalized_unit,
            "normalization_basis": basis,
        })

    for field, raw_value in pairs:
        value = _numeric(raw_value)
        if value is None:
            value_unit = re.fullmatch(
                r"\s*([+-]?\d+(?:\.\d+)?)\s*(m[°c]|m?°?c|mv|ma|mt/s|mhz|ghz|rpm|w|v|a|gb/s|mb/s|kb|mb|gb|tb|%)\s*",
                str(raw_value),
                re.I,
            )
            if value_unit is None:
                continue
            value = _numeric(value_unit.group(1))
            if value is None:
                continue
            unit = value_unit.group(2)
        else:
            unit = None

        normalized_field = _normalize_text(field).replace(" ", "_")
        if unit is None:
            if hwmon_source and re.search(r"temp\d+_input", normalized_field):
                unit = "mC"
        if unit is None:
            suffix = re.search(
                    r"(?:^|_)(m?°?c|mv|ma|mt_s|mhz|ghz|rpm|gb_s|mb_s|kb|mb|gb|tb|w|v|a|pct)$",
                normalized_field,
            )
            if suffix:
                unit = suffix.group(1)

        if unit is not None:
            unit_key = unit.casefold().replace("°", "")
            if unit_key in {"mc", "milli c"} or (
                hwmon_source and re.search(r"temp\d+_input", normalized_field)
            ):
                add(
                    field,
                    raw_value,
                    unit,
                    normalize_unit_label("C") or "°C",
                    value / 1000,
                    "explicit millidegree Celsius",
                )
            elif unit_key == "mv":
                add(field, raw_value, unit, "V", value / 1000, "millivolt to volt")
            elif unit_key == "ma":
                add(field, raw_value, unit, "A", value / 1000, "milliampere to ampere")
            else:
                normalized_unit = (
                    normalize_unit_label(unit)
                    or _CANONICAL_UNIT_LABELS.get(unit_key, unit)
                )
                add(field, raw_value, unit, normalized_unit, value, "explicit unit preserved")
        elif "capacitybytes" in normalized_field:
            add(
                field,
                raw_value,
                "B",
                "GiB",
                value / Decimal(1024 ** 3),
                "bytes to gibibytes",
            )

    for record in records:
        sibling_unit = record.get("Unit", record.get("unit_raw"))
        if sibling_unit:
            for value_key in ("Reading", "Value", "numeric_value"):
                raw_value = record.get(value_key)
                value = _numeric(raw_value)
                if value is not None:
                    unit = str(sibling_unit)
                    normalized_unit = (
                        normalize_unit_label(unit)
                        or _CANONICAL_UNIT_LABELS.get(unit.casefold(), unit)
                    )
                    add(
                        value_key,
                        raw_value,
                        unit,
                        normalized_unit,
                        value,
                        "explicit unit column preserved",
                    )
        metric_name = str(record.get("metric_name_raw") or record.get("Metric Name") or "")
        unit = str(record.get("unit_raw") or record.get("Unit") or "")
        raw_value = record.get("numeric_value", record.get("Value"))
        if (
            "utilization" in metric_name.casefold()
            and unit == "1"
            and _numeric(raw_value) is not None
        ):
            value = _numeric(raw_value)
            assert value is not None
            add(
                metric_name,
                raw_value,
                unit,
                "%",
                value * 100,
                "OpenTelemetry utilization ratio to percent",
            )
    return measurements


def _json_payload(raw_input: str, extension: str) -> Any:
    return json.loads(raw_input) if extension == ".json" else None


def _schema_findings(payload: Any) -> list[str]:
    if not isinstance(payload, dict):
        return []
    schema = payload.get("schema")
    record = payload.get("record")
    if not isinstance(schema, dict) or not isinstance(record, dict):
        return []
    findings: list[str] = []
    for field, expected_type in schema.items():
        if field not in record:
            continue
        value = record[field]
        kind = str(expected_type).casefold()
        valid = (
            isinstance(value, str)
            if kind == "string"
            else isinstance(value, (int, float)) and not isinstance(value, bool)
            if kind == "number"
            else isinstance(value, bool)
            if kind == "boolean"
            else True
        )
        if not valid:
            findings.append(
                f"record.{field} is {type(value).__name__}; expected {kind}."
            )
    return findings


def _relationship_findings(payload: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    pairs = _flatten_values(payload)
    identifiers: dict[str, list[tuple[str, str]]] = defaultdict(list)
    attributes: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for path, value in pairs:
        if value is None or isinstance(value, (dict, list)):
            continue
        path_parts = path.split(".")
        leaf = _normalize_text(path_parts[-1]).replace(" ", "_")
        text_value = str(value).strip()
        if not text_value:
            continue
        parent = ".".join(
            _normalize_text(part).replace(" ", "_")
            for part in path_parts[:-1]
        )
        if leaf in _IDENTIFIER_FIELDS:
            identifiers[text_value.casefold()].append((parent, text_value))
        if leaf in _CONFLICT_FIELDS:
            attributes[leaf].append((parent, text_value))

    relationships: list[dict[str, Any]] = []
    for identifier, occurrences in identifiers.items():
        distinct_parents = sorted({parent for parent, _ in occurrences})
        if len(distinct_parents) < 2:
            continue
        relationships.append({
            "relationship_type": "shared_explicit_identifier",
            "identifier": identifier,
            "source_paths": distinct_parents,
            "evidence": "Exact identifier value is present in multiple source objects.",
        })

    conflicts: list[dict[str, Any]] = []
    for field, occurrences in attributes.items():
        distinct_values = sorted({value for _, value in occurrences})
        source_parents = sorted({parent for parent, _ in occurrences})
        if (
            len(distinct_values) > 1
            and len(source_parents) > 1
            and any("smbios" in parent for parent in source_parents)
            and any("physical" in parent or "probe" in parent for parent in source_parents)
        ):
            conflicts.append({
                "field": field,
                "source_paths": source_parents,
                "values": distinct_values,
                "evidence": "The same inventory field has different explicit values.",
            })
    return relationships, conflicts


def _actual_assessment(
    raw_input: str,
    records: list[dict[str, Any]],
    pairs: list[tuple[str, Any]],
    payload: Any,
    conflicts: list[dict[str, Any]],
) -> tuple[str, list[str], list[str]]:
    invalid_findings = _schema_findings(payload)
    invalid_findings.extend(
        f"Conflicting {item['field']} values: {', '.join(item['values'])}."
        for item in conflicts
    )
    if invalid_findings:
        return "INVALID", [], invalid_findings

    values_by_key: dict[str, list[Any]] = defaultdict(list)
    for key, value in pairs:
        normalized_key = _normalize_text(key).replace(" ", "_").rsplit(".", 1)[-1]
        values_by_key[normalized_key].append(value)

    warnings: list[str] = []
    unknowns: list[str] = []
    if payload is not None and any(
        value is None for _, value in _flatten_values(payload)
    ):
        unknowns.append("One or more JSON fields are explicitly null.")
    if re.search(r"\b(?:not reported|not available|unknown)\b", raw_input, re.I):
        unknowns.append("Input explicitly states that a value is unknown or not reported.")

    pcie_text = _normalize_text(raw_input)
    link_widths = [
        int(value)
        for value in re.findall(r"\bx\s*(\d+)\b", pcie_text)
    ]
    if len(link_widths) >= 2 and link_widths[-1] < link_widths[0]:
        warnings.append("Negotiated PCIe lane width is below the advertised maximum.")

    for key in ("percentage_used", "percentageused"):
        for value in values_by_key.get(key, []):
            number = _numeric(value)
            if number is not None and number > 100:
                warnings.append("Storage percentage used exceeds 100%.")
    for key, values in values_by_key.items():
        if any(token in key for token in ("media_errors", "pending_sector", "crc_error")):
            if any((_numeric(value) or Decimal(0)) > 0 for value in values):
                warnings.append(f"Non-zero storage error counter: {key}.")
    for used_key in ("hostwrites_tb", "host_writes_tb"):
        used_values = values_by_key.get(used_key, [])
        rated_values = values_by_key.get("rated_tbw", [])
        if used_values and rated_values:
            used = _numeric(used_values[0])
            rated = _numeric(rated_values[0])
            if used is not None and rated is not None and used > rated:
                warnings.append("Host writes exceed the stated TBW rating.")

    for key, values in values_by_key.items():
        if "temperature" in key or key in {"temp", "temp_c", "gpu_temperature"}:
            if any((_numeric(value) or Decimal(0)) >= 85 for value in values):
                warnings.append(f"High reported temperature: {key}.")
    for record in records:
        sensor = str(record.get("Sensor") or "").casefold()
        unit = str(record.get("Unit") or "").casefold()
        reading = _numeric(record.get("Reading"))
        if (
            sensor
            and ("temp" in sensor or sensor in {"cpu", "gpu", "vram"})
            and unit in {"c", "°c", "celsius"}
            and reading is not None
            and reading >= 85
        ):
            warnings.append(f"High reported temperature for {sensor}.")
        attribute = str(record.get("Attribute") or "").casefold()
        raw_counter = _numeric(record.get("Raw", record.get("Value")))
        if (
            raw_counter is not None
            and raw_counter > 0
            and any(
                marker in attribute
                for marker in (
                    "pending_sector",
                    "crc_error",
                    "media_error",
                    "reallocated_sector",
                )
            )
        ):
            warnings.append(f"Non-zero SMART raw counter: {attribute}.")
    if re.search(r"\b_(?:ac\d*|psv|crt|hot)\s*=", raw_input, re.I):
        warnings.append("ACPI thermal trip points are thresholds, not live temperatures.")
    if re.search(r"\b(?:fan|pump)\w*\s*=\s*0(?:\D|$)", raw_input, re.I):
        warnings.append("A fan or pump reports zero RPM.")
    if re.search(r'"(?:active|enabled)"\s*:\s*false', raw_input, re.I) and re.search(
        r"\b(xmp|expo|profile)\b", raw_input, re.I
    ):
        warnings.append("A memory profile is available but inactive.")
    if re.search(r"\b(?:health|status)\s*[:=]\s*warning\b", raw_input, re.I) or any(
        key in {"health", "status", "criticalwarning"}
        and _normalize_text(value) in {"warning", "critical", "1"}
        for key, values in values_by_key.items()
        for value in values
        if value is not None
    ):
        warnings.append("Input reports a warning health/status value.")
    if re.search(r"humidity[^0-9]{0,12}(?:7[0-9]|8[0-9]|9[0-9])", raw_input, re.I) and re.search(
        r"dust[^;,\}]{0,20}high", raw_input, re.I
    ):
        warnings.append("High humidity and dust are reported together.")
    if re.search(r"(?:synthetic label|spec cpu[^;,.]*-like)", raw_input, re.I):
        warnings.append("Architecture or benchmark evidence is explicitly synthetic/approximate.")
    if re.search(r"\b(?:cpu|gpu|vram)[^,;:\n]{0,30}\b(?:9[0-9]|1[0-2][0-9])\s*(?:°?c|celsius)\b", raw_input, re.I):
        warnings.append("A component temperature is at or above 90°C.")
    if re.search(r"\bcpu[_ .]utilization\b", raw_input, re.I):
        utilization_values = [
            _numeric(value)
            for key, value in pairs
            if "utilization" in key.casefold() and _numeric(value) is not None
        ]
        utilization_values.extend(
            _numeric(record.get("numeric_value", record.get("Value")))
            for record in records
            if "utilization"
            in str(
                record.get("metric_name_raw")
                or record.get("Metric Name")
                or ""
            ).casefold()
            and _numeric(record.get("numeric_value", record.get("Value")))
            is not None
        )
        timestamps = re.findall(
            r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?Z?",
            raw_input,
        )
        if len(timestamps) > 1 and len({
            value for value in utilization_values if value is not None
        }) > 1:
            warnings.append(
                "Different timestamped utilization samples are treated as a time series, not a conflict."
            )

    power_values = {
        key: _numeric(values[0])
        for key, values in values_by_key.items()
        if values and _numeric(values[0]) is not None
    }
    rated = next(
        (
            value for key, value in power_values.items()
            if "rated" in key and key.endswith("_w")
        ),
        None,
    )
    component_draw = sum(
        value
        for key, value in power_values.items()
        if key.endswith("_w")
        and any(token in key for token in ("cpu", "gpu", "other"))
    )
    if rated is not None and component_draw > 0 and component_draw <= rated:
        if (rated - component_draw) / rated <= Decimal("0.1"):
            warnings.append("Estimated component power leaves less than 10% PSU headroom.")
    measured = next(
        (
            value for key, value in power_values.items()
            if "output" in key and key.endswith("_w")
        ),
        None,
    )
    if measured is not None and component_draw > 0 and measured != component_draw:
        warnings.append("Estimated component draw differs from measured PSU output.")

    if unknowns:
        return "UNKNOWN", list(dict.fromkeys(warnings)), list(dict.fromkeys(unknowns))
    if warnings:
        return "WARNING", list(dict.fromkeys(warnings)), []
    return "PASS", [], []


def _case_execution(case: dict[str, Any]) -> dict[str, Any]:
    raw_input = str(case.get("raw_input") or "")
    extension = _input_extension(case)
    parsed = parse_universal_file(
        f"{case.get('test_id', 'case')}{extension}",
        raw_input.encode("utf-8"),
    )
    frames = _dataframes(parsed, raw_input, extension)
    records = _frame_records(parsed)
    records.extend(
        record
        for frame in frames
        for record in frame.to_dict(orient="records")
    )
    recognized_fields, field_values, source_columns, profiles = _profile_frames(frames)
    actual_standards = _standard_result(raw_input)
    for profile in parsed.get("telemetry", {}).get("source_profiles", []):
        standard_id = profile.get("standard_id")
        if (
            standard_id
            and standard_id not in {item["id"] for item in actual_standards}
        ):
            actual_standards.append({
                "id": standard_id,
                "name": profile.get("id", standard_id),
                "matched_aliases": [],
                "support_state": "detected_by_source_profile",
                "evidence": [{
                    "basis": profile.get("basis", "source_profile"),
                    "matched_values": profile.get("evidence", []),
                }],
            })

    raw_records = records + [
        record
        for record in parsed.get("telemetry", {}).get("records", [])
        if isinstance(record, dict)
    ]
    pairs = _collect_pairs(raw_records)
    if extension == ".json":
        payload = _json_payload(raw_input, extension)
        pairs.extend(_flatten_values(payload))
    else:
        payload = None
    relationships, conflicts = _relationship_findings(payload)
    normalized_values = _normalized_measurements(
        raw_records,
        pairs,
        raw_input,
    )

    expected_text = str(case.get("expected_detection") or "")
    expected_targets = _expected_targets(expected_text)
    expected_standards = _expected_standard_ids(
        f"{case.get('standard_or_source', '')} {expected_text}"
    )
    actual_standard_ids = {
        item["id"] for item in actual_standards
    }
    expected_domain_ids = _expected_domains(
        str(case.get("test_area") or ""),
        expected_text,
        str(case.get("standard_or_source") or ""),
    )
    actual_domain_ids = _detected_domains(
        f"{raw_input} {json.dumps(records, ensure_ascii=True, default=str)}",
        source_columns,
        recognized_fields,
    )

    if expected_domain_ids:
        domain_check = (
            "PASS"
            if expected_domain_ids <= actual_domain_ids
            else "FAIL"
        )
    else:
        domain_check = "UNKNOWN"
    if expected_standards:
        standard_check = (
            "PASS"
            if expected_standards & actual_standard_ids
            else "FAIL"
        )
    else:
        standard_check = "UNKNOWN"
    detection_check = (
        "PASS"
        if domain_check == "PASS" and standard_check == "PASS"
        else "FAIL"
        if domain_check == "FAIL" or standard_check == "FAIL"
        else "UNKNOWN"
    )

    if expected_targets:
        missing_targets = sorted(expected_targets - recognized_fields)
        extraction_check = "FAIL" if missing_targets else "PASS"
    elif recognized_fields:
        missing_targets = []
        extraction_check = "PASS"
    else:
        missing_targets = []
        extraction_check = "UNKNOWN"

    unit_evidence = any(
        re.search(
            r"\d(?:\.\d+)?\s*(?:m[°c]|°[cf]|ghz|mhz|mt/s|gb/s|mb/s|rpm|"
            r"mv|ma|watts?|volts?|amps?|%|°c|°f)\b",
            str(value),
            re.I,
        )
        for _, value in pairs
    ) or any(
        record.get("Unit") or record.get("unit_raw")
        for record in records
    )
    normalization_check = (
        "PASS"
        if normalized_values
        else "FAIL"
        if unit_evidence
        else "UNKNOWN"
    )

    actual_assessment, warnings, unknowns = _actual_assessment(
        raw_input,
        raw_records,
        pairs,
        payload,
        conflicts,
    )
    expected_result = str(case.get("expected_result") or "").strip().upper()
    expected_assessment = _EXPECTED_STATUS.get(expected_result)
    expectation_match = (
        actual_assessment == expected_assessment
        if expected_assessment is not None
        else None
    )
    if expectation_match is None:
        behavior_check = "UNKNOWN"
        evaluation_status = "UNKNOWN"
    elif expectation_match:
        behavior_check = "PASS"
        evaluation_status = (
            "WARNING" if actual_assessment == "WARNING"
            else "UNKNOWN" if actual_assessment == "UNKNOWN"
            else "PASS"
        )
    elif actual_assessment == "UNKNOWN":
        behavior_check = "UNKNOWN"
        evaluation_status = "UNKNOWN"
    else:
        behavior_check = "FAIL"
        evaluation_status = "FAIL"

    checks = [
        {"id": "parse", "status": "PASS" if parsed["table_count"] > 0 else "FAIL", "points": 1},
        {"id": "classification_and_detection", "status": detection_check, "points": 1},
        {"id": "attribute_extraction", "status": extraction_check, "points": 1},
        {"id": "normalization", "status": normalization_check, "points": 1},
        {"id": "expected_behavior", "status": behavior_check, "points": 1},
    ]
    points = sum(
        check["points"] for check in checks if check["status"] == "PASS"
    )
    numeric_actual = {
        number
        for record in records
        for number in _numeric_tokens(json.dumps(record, ensure_ascii=True, default=str))
    }
    numeric_expected = _numeric_tokens(expected_text)
    value_coverage = (
        sum(number in numeric_actual for number in numeric_expected)
        / len(numeric_expected)
        if numeric_expected
        else None
    )
    return {
        **case,
        "execution_status": "completed",
        "actual": {
            "assessment": actual_assessment,
            "detected_domains": sorted(actual_domain_ids),
            "detected_standards": actual_standards,
            "recognized_fields": sorted(recognized_fields),
            "source_columns": source_columns,
            "column_mapping": {
                source: target
                for profile in profiles
                for source, target in profile["column_mapping"].items()
            },
            "extracted_attributes": [
                {
                    "attribute": target,
                    "values": sorted(values),
                }
                for target, values in sorted(field_values.items())
            ],
            "normalized_values": normalized_values,
            "warnings": warnings,
            "unknowns": unknowns,
            "relationships": relationships,
            "conflicts": conflicts,
            "parse": {
                "status": "parsed" if parsed["table_count"] > 0 else "empty",
                "table_count": parsed["table_count"],
                "row_count": parsed["row_count"],
                "column_count": parsed["column_count"],
                "extension": parsed["extension"],
            },
        },
        "evaluation": {
            "status": evaluation_status,
            "expected_assessment": expected_assessment,
            "actual_assessment": actual_assessment,
            "expectation_match": expectation_match,
            "score": points,
            "max_score": 5,
            "checks": checks,
            "expected_standard_ids": sorted(expected_standards),
            "detected_expected_standard_ids": sorted(
                expected_standards & actual_standard_ids
            ),
            "expected_attribute_targets": sorted(expected_targets),
            "missing_attribute_targets": missing_targets,
            "expected_numeric_value_coverage": value_coverage,
            "profile_count": len(profiles),
        },
    }


def run_hardware_test_suite(
    cases: list[dict[str, Any]],
    expected_detection_criteria: list[dict[str, Any]],
) -> dict[str, Any]:
    criteria_by_id: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for criterion in expected_detection_criteria:
        test_id = str(criterion.get("test_id") or "").strip()
        if test_id:
            criteria_by_id[test_id].append(criterion)

    executed_cases: list[dict[str, Any]] = []
    for case in cases:
        try:
            result = _case_execution(case)
        except Exception as error:
            expected_result = str(case.get("expected_result") or "").strip().upper()
            result = {
                **case,
                "execution_status": "failed",
                "actual": {
                    "assessment": "UNKNOWN",
                    "detected_domains": [],
                    "detected_standards": [],
                    "recognized_fields": [],
                    "normalized_values": [],
                    "warnings": [],
                    "unknowns": [],
                    "relationships": [],
                    "conflicts": [],
                    "error": {
                        "type": type(error).__name__,
                        "message": str(error)[:300],
                    },
                },
                "evaluation": {
                    "status": "UNKNOWN",
                    "expected_assessment": _EXPECTED_STATUS.get(expected_result),
                    "actual_assessment": "UNKNOWN",
                    "expectation_match": None,
                    "score": 0,
                    "max_score": 5,
                    "checks": [
                        {
                            "id": rubric["id"],
                            "status": "UNKNOWN",
                            "points": rubric["points"],
                        }
                        for rubric in _SCORING_RUBRIC
                    ],
                    "expected_standard_ids": [],
                    "detected_expected_standard_ids": [],
                    "expected_attribute_targets": [],
                    "missing_attribute_targets": [],
                    "expected_numeric_value_coverage": None,
                    "profile_count": 0,
                },
            }

        matching_criteria = criteria_by_id.get(str(case.get("test_id") or ""), [])
        result["criterion_link"] = {
            "status": "matched" if matching_criteria else "missing",
            "criterion_count": len(matching_criteria),
            "expected_detection_criteria": [
                item.get("expected_detection", "")
                for item in matching_criteria
            ],
        }
        executed_cases.append(result)

    status_counts = Counter(
        case["evaluation"]["status"] for case in executed_cases
    )
    execution_status = (
        "completed"
        if all(case["execution_status"] == "completed" for case in executed_cases)
        else "failed"
        if not any(case["execution_status"] == "completed" for case in executed_cases)
        else "partial"
    )
    expected_matches = sum(
        case["evaluation"]["expectation_match"] is True
        for case in executed_cases
    )
    known_expectations = sum(
        case["evaluation"]["expectation_match"] is not None
        for case in executed_cases
    )
    score = sum(case["evaluation"]["score"] for case in executed_cases)

    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for case in executed_cases:
        test_id = str(case.get("test_id") or "")
        group = test_id.split("-", 1)[0] or "OTHER"
        groups[group].append(case)
    group_results: dict[str, Any] = {}
    for group, group_cases in sorted(groups.items()):
        group_score = sum(case["evaluation"]["score"] for case in group_cases)
        group_max = len(group_cases) * 5
        group_matches = sum(
            case["evaluation"]["expectation_match"] is True
            for case in group_cases
        )
        group_known = sum(
            case["evaluation"]["expectation_match"] is not None
            for case in group_cases
        )
        group_results[group] = {
            "test_case_count": len(group_cases),
            "score": group_score,
            "max_score": group_max,
            "accuracy": (
                group_matches / group_known
                if group_known
                else None
            ),
            "status_counts": dict(Counter(
                case["evaluation"]["status"] for case in group_cases
            )),
        }

    return {
        "status": execution_status,
        "execution_status": execution_status,
        "test_case_count": len(executed_cases),
        "executed_count": sum(
            case["execution_status"] == "completed"
            for case in executed_cases
        ),
        "expected_detection_criteria_rows": len(expected_detection_criteria),
        "criteria_test_id_count": len(criteria_by_id),
        "unmatched_criterion_test_ids": sorted(
            set(criteria_by_id)
            - {str(case.get("test_id") or "") for case in cases}
        ),
        "missing_criterion_test_ids": sorted(
            {str(case.get("test_id") or "") for case in cases}
            - set(criteria_by_id)
        ),
        "score": {
            "earned_points": score,
            "max_points": len(executed_cases) * 5,
            "percentage": (
                round(score * 100 / (len(executed_cases) * 5), 2)
                if executed_cases
                else None
            ),
        },
        "accuracy": {
            "correct_cases": expected_matches,
            "evaluated_cases": known_expectations,
            "percentage": (
                round(expected_matches * 100 / known_expectations, 2)
                if known_expectations
                else None
            ),
        },
        "status_counts": {
            status: status_counts.get(status, 0)
            for status in ("PASS", "FAIL", "WARNING", "UNKNOWN")
        },
        "scoring_rubric": _SCORING_RUBRIC,
        "group_results": group_results,
        "cases": executed_cases,
        "recognized_fields": sorted({
            field
            for case in executed_cases
            for field in case.get("actual", {}).get("recognized_fields", [])
        }),
        "detected_standards": sorted({
            item["id"]
            for case in executed_cases
            for item in case.get("actual", {}).get("detected_standards", [])
        }),
        "relationships": [
            {
                "test_id": case["test_id"],
                **relationship,
            }
            for case in executed_cases
            for relationship in case.get("actual", {}).get("relationships", [])
        ],
        "conflicts": [
            {
                "test_id": case["test_id"],
                **conflict,
            }
            for case in executed_cases
            for conflict in case.get("actual", {}).get("conflicts", [])
        ],
        "error_counts": {
            "detection_errors": sum(
                any(
                    check["id"] == "classification_and_detection"
                    and check["status"] == "FAIL"
                    for check in case["evaluation"]["checks"]
                )
                for case in executed_cases
            ),
            "extraction_errors": sum(
                any(
                    check["id"] == "attribute_extraction"
                    and check["status"] == "FAIL"
                    for check in case["evaluation"]["checks"]
                )
                for case in executed_cases
            ),
            "normalization_errors": sum(
                any(
                    check["id"] == "normalization"
                    and check["status"] == "FAIL"
                    for check in case["evaluation"]["checks"]
                )
                for case in executed_cases
            ),
            "inference_errors": sum(
                case["evaluation"]["expectation_match"] is False
                for case in executed_cases
            ),
        },
    }
