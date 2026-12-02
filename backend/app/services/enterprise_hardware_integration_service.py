from __future__ import annotations

import re
from typing import Any, Literal

import pandas as pd

from app.services.hardware_knowledge_base import (
    load_knowledge_json,
    profile_hardware_dataframe,
)
from app.services.specialized_hardware_analyzers import (
    analyze_specialized_hardware,
)
from app.services.telemetry_interoperability import (
    validate_instance_against_schema,
)


EnterpriseSource = Literal[
    "erp",
    "mes",
    "scada",
    "plc",
    "cmms",
    "monitoring",
    "hardware_management",
]

_FIELD_ALIASES: dict[str, set[str]] = {
    "asset_id": {
        "asset id",
        "device id",
        "equipment id",
        "machine id",
        "tag id",
        "serial number",
        "serial",
        "host id",
    },
    "asset_name": {
        "asset name",
        "device name",
        "equipment name",
        "machine name",
        "host name",
        "hostname",
        "tag name",
    },
    "manufacturer": {"manufacturer", "vendor", "make"},
    "model": {"model", "model number", "product model"},
    "component_type": {
        "asset type",
        "component",
        "component type",
        "device type",
        "equipment type",
        "hardware type",
    },
    "status": {
        "asset status",
        "device status",
        "equipment status",
        "machine status",
        "status",
        "state",
    },
    "location": {
        "location",
        "site",
        "plant",
        "line",
        "work center",
        "production line",
    },
    "timestamp": {
        "timestamp",
        "time",
        "datetime",
        "date time",
        "event time",
        "collected",
        "collected at",
    },
    "metric_name": {
        "metric",
        "metric name",
        "measurement",
        "measurement name",
        "process variable",
        "tag",
        "sensor",
        "sensor name",
    },
    "value": {
        "value",
        "reading",
        "measurement value",
        "metric value",
        "process value",
    },
    "unit": {"unit", "units", "uom", "measurement unit", "reading unit"},
    "firmware_version": {
        "firmware",
        "firmware version",
        "bios version",
        "uefi version",
    },
    "maintenance_action": {
        "maintenance action",
        "work order",
        "work order description",
        "repair action",
    },
    "alarm_code": {"alarm code", "error code", "fault code", "event code"},
}
_NORMALIZED_ALIASES = {
    re.sub(r"[^a-z0-9]+", " ", alias.lower()).strip(): target
    for target, aliases in _FIELD_ALIASES.items()
    for alias in aliases
}

_IT_SIGNALS = {
    "cpu": re.compile(r"\bcpu\b"),
    "gpu": re.compile(r"\bgpu\b"),
    "processor": re.compile(r"\bprocessor\b"),
    "memory": re.compile(r"\b(?:ram|memory|ddr[345]|vram)\b"),
    "storage": re.compile(r"\b(?:ssd|hdd|nvme|sata|storage)\b"),
    "system_firmware": re.compile(r"\b(?:bios|uefi|motherboard)\b"),
    "computer": re.compile(r"\b(?:computer|workstation|server)\b"),
    "pcie": re.compile(r"\bpcie\b"),
}
_OT_SIGNALS = {
    "plc": re.compile(r"\bplc\b"),
    "scada": re.compile(r"\bscada\b"),
    "industrial_controller": re.compile(
        r"\b(?:industrial controller|motion controller|logic controller|"
        r"control cabinet)\b"
    ),
    "motor_or_drive": re.compile(
        r"\b(?:motor|servo|vfd|variable frequency drive)\b"
    ),
    "actuator_or_robot": re.compile(r"\b(?:actuator|robot|robotic)\b"),
    "industrial_process": re.compile(
        r"\b(?:industrial|process variable|pressure|flow(?: rate)?|vibration|"
        r"hydraulic|pneumatic)\b"
    ),
    "tag_identity": re.compile(r"\b(?:plc tag|i/o module)\b"),
}

_OUTPUT_SCHEMA = load_knowledge_json(
    "schemas/enterprise_hardware_integration_schema.json"
)


def _normalize_header(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value).lower()).strip()


def _classify_record(
    row: dict[str, Any],
    columns: list[str],
) -> tuple[str, list[dict[str, str]]]:
    text_parts: list[tuple[str, str]] = []
    for column in columns:
        value = row.get(column)
        if value is None or pd.isna(value):
            continue
        text_parts.append(("header", column.lower()))
        text_parts.append(("value", str(value).lower()))

    matches: dict[str, set[tuple[str, str]]] = {
        "it_hardware": set(),
        "ot_equipment": set(),
    }
    for source, text in text_parts:
        for signal, pattern in _IT_SIGNALS.items():
            if pattern.search(text):
                matches["it_hardware"].add((signal, source))
        for signal, pattern in _OT_SIGNALS.items():
            if pattern.search(text):
                matches["ot_equipment"].add((signal, source))

    it_present = bool(matches["it_hardware"])
    ot_present = bool(matches["ot_equipment"])
    if it_present and ot_present:
        domain = "mixed"
    elif it_present:
        domain = "it_hardware"
    elif ot_present:
        domain = "ot_equipment"
    else:
        domain = "unclassified"
    evidence = [
        {"domain": domain_name, "signal": signal, "observed_in": observed_in}
        for domain_name, signals in matches.items()
        for signal, observed_in in sorted(signals)
    ]
    return domain, evidence


def _canonical_fields(
    row: dict[str, Any],
    columns: list[str],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    canonical: dict[str, Any] = {}
    conflicts: list[dict[str, Any]] = []
    for column in columns:
        target = _NORMALIZED_ALIASES.get(_normalize_header(column))
        if target is None:
            continue
        value = row.get(column)
        if value is None or pd.isna(value):
            continue
        if target not in canonical:
            canonical[target] = value
        elif canonical[target] != value:
            conflicts.append(
                {
                    "field": target,
                    "source_column": column,
                    "raw_value": value,
                }
            )
    return canonical, conflicts


def _as_raw_value(value: Any) -> Any:
    if value is None or pd.isna(value):
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    if hasattr(value, "item"):
        return value.item()
    return value


def analyze_enterprise_export(
    dataframe: pd.DataFrame,
    *,
    source_system: EnterpriseSource,
    source_filename: str,
    source_sha256: str,
    plant_id: int,
) -> dict[str, Any]:
    columns = [str(column) for column in dataframe.columns]
    original_rows = dataframe.to_dict(orient="records")
    records: list[dict[str, Any]] = []
    domain_counts = {
        "it_hardware": 0,
        "ot_equipment": 0,
        "mixed": 0,
        "unclassified": 0,
    }

    for row_index, row in enumerate(original_rows):
        domain, evidence = _classify_record(row, columns)
        domain_counts[domain] += 1
        canonical, conflicts = _canonical_fields(row, columns)
        raw_values = {
            column: _as_raw_value(row.get(column))
            for column in columns
        }
        asset_id = canonical.get("asset_id")
        records.append(
            {
                "record_id": f"{source_system}:{source_sha256[:12]}:{row_index + 1}",
                "asset_key": (
                    f"{plant_id}:{source_system}:{asset_id}"
                    if asset_id is not None
                    else None
                ),
                "row_number": row_index + 2,
                "domain": domain,
                "classification_evidence": evidence,
                "canonical_fields": canonical,
                "canonical_field_conflicts": conflicts,
                "raw_values": raw_values,
            }
        )

    it_rows = [
        original_rows[index]
        for index, record in enumerate(records)
        if record["domain"] == "it_hardware"
    ]
    it_analysis: dict[str, Any] | None = None
    if it_rows:
        it_dataframe = pd.DataFrame(it_rows, columns=dataframe.columns)
        hardware_profile = profile_hardware_dataframe(it_dataframe)
        it_analysis = analyze_specialized_hardware(
            it_dataframe,
            hardware_profile=hardware_profile,
        )

    ot_records = [
        record for record in records if record["domain"] == "ot_equipment"
    ]
    mixed_records = [record for record in records if record["domain"] == "mixed"]
    unclassified_count = domain_counts["unclassified"]
    status_value = (
        "insufficient_data"
        if not records
        else "completed_with_warnings"
        if unclassified_count
        else "completed"
    )
    result = {
        "schema_version": "1.0.0",
        "status": status_value,
        "mode": "read_only_file_export_preview",
        "source": {
            "system": source_system,
            "filename": source_filename,
            "sha256": source_sha256,
            "plant_id": plant_id,
            "row_count": len(records),
            "source_rows_persisted": False,
        },
        "domain_summary": {
            **domain_counts,
            "row_count": len(records),
        },
        "records": records,
        "specialized_analysis": {
            "it_hardware": it_analysis,
            "ot_equipment": {
                "status": (
                    "observations_available"
                    if ot_records
                    else "insufficient_data"
                ),
                "record_count": len(ot_records),
                "telemetry_record_count": sum(
                    bool(
                        record["canonical_fields"].get("metric_name")
                        is not None
                        or record["canonical_fields"].get("value") is not None
                    )
                    for record in ot_records
                ),
                "maintenance_record_count": sum(
                    record["canonical_fields"].get("maintenance_action")
                    is not None
                    for record in ot_records
                ),
                "alarm_record_count": sum(
                    record["canonical_fields"].get("alarm_code") is not None
                    for record in ot_records
                ),
                "analysis_policy": (
                    "OT observations are catalogued with provenance; no "
                    "process limits, failure diagnosis, or control actions "
                    "are inferred."
                ),
            },
            "mixed_record_count": len(mixed_records),
        },
        "limitations": [
            "This endpoint previews exported CSV/XLSX data only; it does not connect to a live enterprise system.",
            "Live ERP, MES, SCADA, PLC, CMMS, monitoring, and hardware-management adapters are not connected.",
            "PLC control, writes, commands, and remote configuration are disabled.",
            "Rows are classified independently; unclassified rows require review.",
            "Raw values and original columns are preserved; units are accepted only from explicit unit columns.",
        ],
    }
    validation = validate_instance_against_schema(result, _OUTPUT_SCHEMA)
    if not validation["valid"]:
        raise ValueError(
            "Enterprise integration output failed schema validation: "
            f"{validation['errors']}"
        )
    return result
