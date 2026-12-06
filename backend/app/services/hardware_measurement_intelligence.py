from __future__ import annotations

import math
import re
from functools import lru_cache
from typing import Any

from app.services.hardware_knowledge_base import load_knowledge_json, normalize_unit_label


_NUMBER_WITH_UNIT = re.compile(
    r"^\s*([+-]?(?:\d+(?:,\d{3})*(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)"
    r"\s*(.*?)\s*$"
)


def _json_scalar(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    item = getattr(value, "item", None)
    if callable(item):
        return item()
    return str(value)


@lru_cache(maxsize=1)
def _unit_metadata() -> tuple[
    dict[str, str],
    dict[str, Any],
    list[str],
    list[str],
]:
    data = load_knowledge_json("dictionaries/unit_dictionary.json")
    dimensions: dict[str, str] = {}
    suffixes: set[str] = set()
    canonical_units: list[str] = []
    for dimension, units in data.get("normalization", {}).items():
        if not isinstance(units, dict):
            continue
        for canonical, aliases in units.items():
            dimensions[str(canonical).casefold()] = str(dimension)
            suffixes.add(str(canonical))
            canonical_units.append(str(canonical))
            if isinstance(aliases, list):
                for alias in aliases:
                    dimensions[str(alias).casefold()] = str(dimension)
                    suffixes.add(str(alias))
    return (
        dimensions,
        data.get("conversion_rules", {}),
        sorted(suffixes, key=len, reverse=True),
        sorted(canonical_units, key=len, reverse=True),
    )


def unit_dimension(unit: str | None) -> str | None:
    if not unit:
        return None
    dimensions, _, _, _ = _unit_metadata()
    try:
        normalized = normalize_unit_label(unit)
    except ValueError:
        return None
    if normalized is None:
        return None
    return dimensions.get(normalized.casefold())


def unit_from_header(header: str) -> str | None:
    bracketed = re.search(r"[\[(]([^\])]+)[\])]\s*$", header)
    if bracketed:
        candidate = bracketed.group(1).strip()
        if unit_dimension(candidate):
            return candidate

    _, _, suffixes, canonical_units = _unit_metadata()
    for suffix in canonical_units:
        if re.search(
            rf"(?:^|[_\s\[(]){re.escape(suffix)}\s*[\])]*$",
            header,
        ):
            return suffix
    for suffix in suffixes:
        match = re.search(
            rf"(?:^|[_\s\[(])({re.escape(suffix)})\s*[\])]*$",
            header,
            re.IGNORECASE,
        )
        if match:
            return match.group(1).strip()
    return None


def normalize_measurement(
    value: Any,
    raw_unit: str | None,
    *,
    expected_dimension: str | None = None,
) -> dict[str, Any]:
    conversion_rule_version = load_knowledge_json(
        "dictionaries/unit_dictionary.json"
    ).get("version", "unversioned")
    result: dict[str, Any] = {
        "raw_value": _json_scalar(value),
        "raw_unit": raw_unit,
        "embedded_unit": None,
        "numeric_value": None,
        "normalized_value": None,
        "normalized_unit": None,
        "unit_dimension": None,
        "unit_compatibility": "unknown",
        "conversion_applied": False,
        "conversion_method": None,
        "conversion_rule_id": None,
        "conversion_rule_version": conversion_rule_version,
        "status": "invalid_numeric",
    }

    match = _NUMBER_WITH_UNIT.fullmatch(str(value)) if value is not None else None
    if isinstance(value, bool):
        return result
    try:
        numeric_value = (
            float(value)
            if isinstance(value, (int, float))
            else float(match.group(1).replace(",", ""))
            if match
            else None
        )
    except (TypeError, ValueError, OverflowError):
        return result
    if numeric_value is None or not math.isfinite(numeric_value):
        return result
    result["numeric_value"] = numeric_value

    embedded_unit = match.group(2).strip() if match else ""
    result["embedded_unit"] = embedded_unit or None
    provided_unit = str(raw_unit).strip() if raw_unit else ""
    if embedded_unit and provided_unit:
        try:
            embedded_normalized = normalize_unit_label(embedded_unit)
            provided_normalized = normalize_unit_label(provided_unit)
        except ValueError:
            result["status"] = "ambiguous_unit"
            return result
        if (
            embedded_normalized is None
            or provided_normalized is None
            or embedded_normalized.casefold() != provided_normalized.casefold()
        ):
            result["status"] = "conflicting_units"
            result["unit_compatibility"] = "incompatible"
            return result
    source_unit = provided_unit or embedded_unit
    result["raw_unit"] = source_unit or None
    if not source_unit:
        result["status"] = "missing_unit"
        return result

    try:
        normalized_unit = normalize_unit_label(source_unit)
    except ValueError:
        result["status"] = "ambiguous_unit"
        return result
    dimension = unit_dimension(source_unit)
    if normalized_unit is None or dimension is None:
        result["status"] = "unsupported_unit"
        return result
    result["unit_dimension"] = dimension
    result["normalized_unit"] = normalized_unit
    if expected_dimension and dimension != expected_dimension:
        result["status"] = "incompatible_unit"
        result["unit_compatibility"] = "incompatible"
        return result
    result["unit_compatibility"] = "compatible"

    _, conversion_rules, _, _ = _unit_metadata()
    dimension_rules = conversion_rules.get(dimension, {})
    conversion = dimension_rules.get(normalized_unit)
    if not isinstance(conversion, dict):
        result["normalized_value"] = numeric_value
        result["conversion_method"] = "identity"
        result["conversion_rule_id"] = (
            f"{dimension}:{normalized_unit}"
        )
        result["status"] = "normalized"
        return result

    scale = float(conversion.get("scale", 1))
    offset = float(conversion.get("offset", 0))
    normalized_value = numeric_value * scale + offset
    if not math.isfinite(normalized_value):
        result["status"] = "invalid_conversion"
        result["unit_compatibility"] = "incompatible"
        result["normalized_unit"] = None
        return result

    base_unit = conversion.get("base_unit") or conversion_rules.get(
        "base_units", {}
    ).get(dimension)
    if not isinstance(base_unit, str):
        raise ValueError(f"Missing canonical unit for dimension {dimension!r}.")
    result["normalized_value"] = normalized_value
    result["normalized_unit"] = base_unit
    result["conversion_method"] = (
        "scale_offset"
        if scale != 1 or offset != 0
        else "identity"
    )
    result["conversion_rule_id"] = (
        f"{dimension}:{normalized_unit}->{base_unit}"
    )
    result["conversion_applied"] = (
        normalized_unit.casefold() != base_unit.casefold()
        or scale != 1
        or offset != 0
    )
    result["status"] = "normalized"
    return result
