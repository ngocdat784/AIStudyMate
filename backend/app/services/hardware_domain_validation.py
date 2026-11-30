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
    "pcie.lane_width": "positive_integer",
    "pcie.max_lane_width": "positive_integer",
    "pcie.negotiated_lane_width": "positive_integer",
    "nvme.namespace_count_reported": "non_negative_integer",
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


def _missing(value: Any) -> bool:
    return value is None or pd.isna(value) or (
        isinstance(value, str) and not value.strip()
    )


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
            for row_index, value in dataframe[source_column].items():
                if _missing(value):
                    continue
                assessed_values += 1
                if not _value_is_valid(value, rule):
                    invalid_count += 1
                    invalid_rows_by_sheet.setdefault(sheet_name, set()).add(
                        int(row_index) + 1
                    )
            if invalid_count:
                invalid_values[f"{sheet_name}.{source_column}"] = invalid_count
            checks.append({
                "field": attribute_id,
                "source_sheet": sheet_name,
                "source_column": source_column,
                "rule": rule,
                "checked_values": int(dataframe[source_column].map(
                    lambda value: not _missing(value)
                ).sum()),
                "invalid_values": invalid_count,
                "status": "warning" if invalid_count else "passed",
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
                maximum = _integer(row[max_column])
                negotiated = _integer(row[negotiated_column])
                if maximum is None or negotiated is None:
                    continue
                compared_values += 1
                assessed_values += 1
                if negotiated > maximum:
                    invalid_count += 1
                    invalid_rows_by_sheet.setdefault(sheet_name, set()).add(
                        int(row_index)
                    )
            if invalid_count:
                invalid_values[
                    f"{sheet_name}.negotiated_lane_width_gt_max"
                ] = invalid_count
            checks.append({
                "field": "pcie.max_vs_negotiated_lane_width",
                "source_sheet": sheet_name,
                "source_column": f"{max_column}, {negotiated_column}",
                "rule": "negotiated_not_greater_than_maximum",
                "checked_values": compared_values,
                "invalid_values": invalid_count,
                "status": "warning" if invalid_count else "passed",
            })

    invalid_count = sum(invalid_values.values())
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
        "invalid_rows": sum(len(rows) for rows in invalid_rows_by_sheet.values()),
        "invalid_rows_by_sheet": {
            name: sorted(rows)
            for name, rows in sorted(invalid_rows_by_sheet.items())
        },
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
