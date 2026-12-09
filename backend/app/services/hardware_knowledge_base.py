from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

import pandas as pd


_KNOWLEDGE_BASE_ROOT_CANDIDATES = (
    Path(__file__).resolve().parents[3] / "knowledge_base",
    Path(__file__).resolve().parents[2] / "knowledge_base",
)


def _knowledge_base_root() -> Path:
    for candidate in _KNOWLEDGE_BASE_ROOT_CANDIDATES:
        if candidate.is_dir():
            return candidate.resolve()
    return _KNOWLEDGE_BASE_ROOT_CANDIDATES[0].resolve()


@lru_cache(maxsize=None)
def load_knowledge_json(relative_path: str) -> dict[str, Any]:
    root = _knowledge_base_root()
    path = (root / relative_path).resolve()
    if root not in path.parents:
        raise ValueError("Knowledge base path must remain inside knowledge_base.")
    try:
        with path.open(encoding="utf-8") as file:
            data = json.load(file)
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(
            f"Could not load HardwareAI knowledge file: {relative_path}"
        ) from error
    if not isinstance(data, dict):
        raise ValueError(f"Knowledge file must contain a JSON object: {relative_path}")
    return data


@lru_cache(maxsize=1)
def _attribute_metadata_by_id() -> dict[str, dict[str, Any]]:
    return {
        str(attribute["id"]): attribute
        for attribute in load_knowledge_json(
            "dictionaries/attribute_dictionary.json"
        ).get("attributes", [])
        if attribute.get("id")
    }


def _normalize_header(value: Any) -> str:
    return re.sub(
        r"[\W]+",
        "_",
        str(value).strip().casefold(),
        flags=re.UNICODE,
    ).strip("_")


def get_knowledge_column_aliases() -> dict[str, tuple[str, ...]]:
    data = load_knowledge_json("dictionaries/column_aliases.json")
    fields = data.get("fields")
    if not isinstance(fields, dict):
        raise ValueError("Knowledge column aliases must define a fields object.")
    aliases: dict[str, tuple[str, ...]] = {}
    for target, values in fields.items():
        if not isinstance(target, str) or not target:
            raise ValueError(f"Unsupported knowledge column target: {target!r}")
        if not isinstance(values, list) or not all(
            isinstance(value, str) for value in values
        ):
            raise ValueError(f"Aliases must be a list of strings: {target}")
        aliases[target] = tuple(values)
    return aliases


def _taxonomy_categories() -> list[dict[str, Any]]:
    data = load_knowledge_json("taxonomies/hardware_categories.json")
    categories = data.get("categories")
    if not isinstance(categories, list):
        raise ValueError("Hardware taxonomy must contain a categories list.")
    return categories


def _match_sensors(column: str) -> list[dict[str, Any]]:
    data = load_knowledge_json("dictionaries/sensor_dictionary.json")
    sensors = data.get("sensors")
    if not isinstance(sensors, list):
        raise ValueError("Sensor dictionary must contain a sensors list.")
    normalized = _normalize_header(column).replace("_", " ")
    if re.search(r"\bpower on hours?\b", normalized):
        return []
    matches: list[tuple[int, dict[str, Any]]] = []
    for sensor in sensors:
        if not isinstance(sensor, dict):
            continue
        aliases = sensor.get("aliases", [])
        matched_lengths = [
            len(_normalize_header(alias).replace("_", " "))
            for alias in aliases
            if re.search(
                rf"(?<!\w){re.escape(_normalize_header(alias).replace('_', ' '))}(?!\w)",
                normalized,
            )
        ]
        if matched_lengths:
            matches.append((
                max(matched_lengths),
                {
                    "id": str(sensor["id"]),
                    "unit": str(sensor["unit"]),
                    "category": str(sensor["category"]),
                    "domains": [
                        str(domain)
                        for domain in sensor.get(
                            "domains",
                            [sensor["category"]],
                        )
                    ],
                },
            ))
    if not matches:
        return []
    longest_match = max(length for length, _ in matches)
    return [
        sensor
        for length, sensor in matches
        if length == longest_match
    ]


def _infer_unknown_field(
    source: str,
    values: pd.Series,
    category: str | None,
) -> dict[str, Any]:
    samples = values.dropna().loc[lambda series: series.astype(str).str.strip().ne("")].head(100)
    sample_values = [value for value in samples.tolist()]
    normalized_name = _normalize_header(source).replace("_", " ")
    if not sample_values:
        inferred_type = "unknown"
    else:
        parsed_json = []
        for value in sample_values:
            if not isinstance(value, str):
                parsed_json.append(None)
                continue
            try:
                parsed_json.append(json.loads(value))
            except json.JSONDecodeError:
                parsed_json.append(None)
        if all(isinstance(value, (dict, list)) for value in parsed_json):
            inferred_type = "json"
        elif all(
            isinstance(value, (bool,)) or str(value).strip().casefold() in {
                "true", "false", "yes", "no", "on", "off",
            }
            for value in sample_values
        ):
            inferred_type = "boolean"
        elif (
            re.search(r"\b(date|time|timestamp|collected at)\b", normalized_name)
            and pd.to_datetime(
                pd.Series(sample_values),
                format="mixed",
                errors="coerce",
            ).notna().all()
        ):
            inferred_type = "datetime"
        else:
            numeric_values = pd.to_numeric(
                pd.Series(sample_values),
                errors="coerce",
            )
            if numeric_values.notna().all():
                inferred_type = (
                    "integer"
                    if (numeric_values % 1 == 0).all()
                    else "number"
                )
            else:
                inferred_type = "string"

    if inferred_type == "json" and "payload" in normalized_name:
        inferred_meaning = "Structured payload; schema and semantics are unknown."
    elif inferred_type in {"integer", "number"} and any(
        word in normalized_name for word in ("metric", "reading", "value")
    ):
        inferred_meaning = "Numeric measurement; semantic meaning is unconfirmed."
    elif any(word in normalized_name for word in ("id", "identifier", "code")):
        inferred_meaning = "Identifier; namespace and semantics are unconfirmed."
    else:
        inferred_meaning = "Meaning cannot be inferred reliably from available data."

    return {
        "source_column": source,
        "inferred_category": category,
        "inferred_type": inferred_type,
        "inferred_meaning": inferred_meaning,
    }


def _semantic_label_key(value: Any) -> str:
    text = str(value).strip()
    from app.services.hardware_measurement_intelligence import unit_from_header

    header_unit = unit_from_header(text)
    if header_unit:
        text = re.sub(
            rf"(?:\s+|\[|\(){re.escape(header_unit)}\s*[\])]*$",
            "",
            text,
            flags=re.IGNORECASE,
        )
    text = re.sub(r"\s*[\[(][^\])]+[\])]\s*$", "", text)
    return _normalize_header(text).replace("_", " ")


def _is_missing_scalar(value: Any) -> bool:
    return pd.api.types.is_scalar(value) and bool(pd.isna(value))


def _semantic_rules_for_label(
    label: Any,
) -> list[tuple[dict[str, Any], str]]:
    data = load_knowledge_json(
        "dictionaries/semantic_attribute_rules.json"
    )
    key = _semantic_label_key(label)
    return [
        (rule, alias)
        for rule in data.get("rules", [])
        for alias in rule.get("aliases", [])
        if _semantic_label_key(alias) == key
    ]


def _unit_dimension(unit: Any) -> str | None:
    try:
        normalized_unit = (
            normalize_unit_label(str(unit)) if unit is not None else None
        )
    except ValueError:
        return None
    if normalized_unit is None:
        return None
    normalization = load_knowledge_json(
        "dictionaries/unit_dictionary.json"
    )["normalization"]
    return next(
        (
            dimension
            for dimension, units in normalization.items()
            if normalized_unit in units
        ),
        None,
    )


def _embedded_unit(value: Any) -> str | None:
    match = re.fullmatch(
        r"\s*[+-]?(?:\d+(?:\.\d*)?|\.\d+)\s*(.*?)\s*",
        str(value),
    )
    if not match or not match.group(1).strip():
        return None
    unit = match.group(1).strip()
    return unit if _unit_dimension(unit) is not None else None


def _resolve_semantic_attribute(
    label: Any,
    units: list[Any],
    context: str,
    device_context: str,
) -> dict[str, Any] | None:
    label = str(label).replace("_", " ").replace("-", " ")
    unit_dimensions = {
        dimension
        for unit in units
        if (dimension := _unit_dimension(unit)) is not None
    }
    if len(unit_dimensions) != 1:
        return None
    dimension = next(iter(unit_dimensions))
    matches = []
    for rule, alias in _semantic_rules_for_label(label):
        if rule.get("require_device_context"):
            matched_context = device_context
        else:
            matched_context = f"{label} {context}"
        context_pattern = rule.get("context_pattern")
        if not context_pattern or not re.search(
            str(context_pattern),
            matched_context,
            re.I,
        ):
            continue
        expected_dimension = rule.get("unit_dimension")
        target = rule.get("target_attribute")
        if expected_dimension:
            if dimension != expected_dimension:
                continue
        else:
            target = rule.get("target_by_unit_dimension", {}).get(dimension)
            if not target:
                continue
        matches.append({
            "rule_id": rule["id"],
            "matched_alias": alias,
            "target_attribute": str(target),
            "unit_dimension": dimension,
            "confidence": 0.99,
            "confidence_level": "high",
            "mapping_method": "contextual_rule",
            "unit": str(units[0]) if units else None,
            "evidence": {
                "matched_label": str(label),
                "unit_dimension": dimension,
                "context": matched_context.strip(),
            },
        })
    targets = {item["target_attribute"] for item in matches}
    if len(targets) != 1:
        return None
    result = max(matches, key=lambda item: len(item["matched_alias"]))
    attribute = _attribute_metadata_by_id().get(
        result["target_attribute"],
        {},
    )
    result["value_type"] = attribute.get("data_type", "unknown")
    result["data_type"] = attribute.get(
        "value_kind",
        "version"
        if result["target_attribute"].endswith("_version")
        or ".version" in result["target_attribute"]
        else "measurement"
        if result.get("unit_dimension")
        else "categorical",
    )
    result["value_kind"] = result["data_type"]
    result["entity"] = _semantic_entity(
        result["target_attribute"],
        str(attribute.get("category", "")),
    )
    result["requires_review"] = False
    return result


def _semantic_entity(attribute: str, category: str = "") -> str:
    normalized = attribute.casefold()
    if normalized.startswith("memory.vram") or normalized in {
        "gpu.vram_capacity",
        "gpu.vram_used",
    }:
        return "gpu_memory"
    if normalized.startswith("memory.system") or normalized.startswith("memory."):
        return "system_memory"
    if normalized.startswith("cpu") or category == "cpu":
        return "cpu"
    if normalized.startswith("gpu") or category == "gpu":
        return "gpu"
    if normalized.startswith("storage"):
        return "storage"
    if normalized.startswith(("bios", "smbios", "firmware")):
        return "firmware"
    if normalized.startswith("power_thermal."):
        if "gpu" in normalized:
            return "gpu"
        if "memory" in normalized:
            return "system_memory"
        if "storage" in normalized:
            return "storage"
        if "cpu" in normalized:
            return "cpu"
        return "system"
    return category or "system"


def _context_columns(dataframe: pd.DataFrame) -> list[str]:
    candidates = []
    for column in dataframe.columns:
        key = _normalize_header(column)
        if (
            key in {
                "device",
                "device_name",
                "component",
                "hardware",
                "product",
                "product_name",
                "model",
                "cpu",
                "gpu",
                "memory",
                "storage",
            }
            or key.endswith("_model")
        ):
            candidates.append(str(column))
    return candidates


def _taxonomy_profile(dataframe: pd.DataFrame) -> dict[str, Any]:
    taxonomy = load_knowledge_json("taxonomies/hardware_taxonomy.json")
    component_matches: list[dict[str, Any]] = []
    for component in taxonomy.get("components", []):
        component_id = str(component["id"])
        relevant_cells: list[tuple[str, str]] = []
        aliases = [
            str(alias)
            for alias in component.get("aliases", [])
            if str(alias).strip()
        ]
        for column in dataframe.columns:
            column_name = str(column)
            normalized_column_name = _normalize_header(column_name)
            if component_id == "memory" and re.search(
                r"\b(gpu|vram|video)\b",
                normalized_column_name.replace("_", " "),
            ):
                continue
            header_matches = any(
                re.search(
                    rf"(?<!\w){re.escape(alias.casefold())}(?!\w)",
                    column_name.casefold(),
                )
                for alias in aliases
            )
            for value in dataframe[column].dropna().astype(str).unique():
                value = value.strip()
                if not value:
                    continue
                value_matches = any(
                    re.search(
                        rf"(?<!\w){re.escape(alias.casefold())}(?!\w)",
                        value.casefold(),
                    )
                    for alias in aliases
                )
                if header_matches or value_matches:
                    relevant_cells.append((column_name, value))
        if not relevant_cells:
            continue

        evidence_text = " ".join(
            f"{column} {value}" for column, value in relevant_cells
        )
        matched_vendors = sorted({
            str(vendor["id"])
            for vendor in component.get("vendors", [])
            if any(
                re.search(
                    rf"(?<!\w){re.escape(str(alias).casefold())}(?!\w)",
                    evidence_text.casefold(),
                )
                for alias in vendor.get("aliases", [])
            )
        })
        matched_architectures = sorted({
            str(architecture["id"])
            for architecture in component.get("architectures", [])
            if any(
                re.search(
                    rf"(?<!\w){re.escape(str(alias).casefold())}(?!\w)",
                    evidence_text.casefold(),
                )
                for alias in architecture.get("aliases", [])
            )
        })
        matched_properties = {}
        for property_name in ("technologies", "interfaces"):
            matches = sorted({
                str(item)
                for item in component.get(property_name, [])
                if re.search(
                    rf"(?<!\w){re.escape(str(item).casefold())}(?!\w)",
                    evidence_text.casefold(),
                )
            })
            if matches:
                matched_properties[property_name] = matches
        component_matches.append({
            "id": component_id,
            "label": component["label"],
            "category": component["category"],
            "vendors": matched_vendors,
            "architectures": matched_architectures,
            **matched_properties,
            "evidence": [
                {"column": column, "value": value}
                for column, value in dict.fromkeys(relevant_cells)
            ][:20],
        })

    detected_ids = {item["id"] for item in component_matches}
    relationships = load_knowledge_json(
        "taxonomies/hardware_relationships.json"
    ).get("relationships", [])
    relationship_candidates = [
        {
            **relationship,
            "status": "catalog_relationship_not_observed",
            "observed": False,
        }
        for relationship in relationships
        if relationship.get("from") in detected_ids
        and relationship.get("to") in detected_ids
    ]
    return {
        "version": taxonomy["version"],
        "detected_components": component_matches,
        "relationship_candidates": relationship_candidates,
    }


def profile_hardware_dataframe(
    dataframe: pd.DataFrame,
    *,
    reference_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    aliases = get_knowledge_column_aliases()
    alias_to_target: dict[str, str] = {}
    for target, names in aliases.items():
        for alias in (target, target.removeprefix("attributes."), *names):
            normalized = _normalize_header(alias)
            existing = alias_to_target.get(normalized)
            if existing is not None and existing != target:
                raise ValueError(
                    f"Knowledge alias {alias!r} maps to multiple attributes."
                )
            alias_to_target[normalized] = target

    column_mapping: dict[str, str] = {}
    unknown_fields: list[dict[str, Any]] = []
    mapped_categories: set[str] = set()
    unit_mappings: list[dict[str, Any]] = []
    recognized_sensors: list[dict[str, Any]] = []
    semantic_mappings: list[dict[str, Any]] = []
    unresolved_semantics: list[dict[str, Any]] = []
    unit_dictionary = load_knowledge_json("dictionaries/unit_dictionary.json")
    attribute_dictionary = load_knowledge_json(
        "dictionaries/attribute_dictionary.json"
    )
    attribute_categories = {
        str(attribute.get("id")): str(attribute.get("category"))
        for attribute in attribute_dictionary.get("attributes", [])
    }
    attribute_metadata = {
        str(attribute.get("id")): attribute
        for attribute in attribute_dictionary.get("attributes", [])
        if attribute.get("id")
    }
    normalized_columns = {
        _normalize_header(column): str(column)
        for column in dataframe.columns
    }
    sensor_column = next(
        (
            normalized_columns[name]
            for name in (
                "sensor",
                "sensor_name",
                "sensor_label",
                "metric_name",
            )
            if name in normalized_columns
        ),
        None,
    )
    unit_columns = [
        normalized_columns[name]
        for name in (
            "unit",
            "units",
            "uom",
            "measurement_unit",
            "reading_unit",
            "metric_unit",
        )
        if name in normalized_columns
    ]
    context_columns = _context_columns(dataframe)
    numeric_columns = [
        candidate
        for candidate in dataframe.columns
        if pd.to_numeric(dataframe[candidate], errors="coerce").notna().any()
    ]

    def add_attribute_category(category: str | None) -> None:
        if category == "cpu":
            mapped_categories.add("cpu_processor")
        elif category == "gpu":
            mapped_categories.add("gpu_graphics")
        elif category:
            mapped_categories.add(category)

    def record_sensor_matches(
        source_column: str,
        matches: list[dict[str, Any]],
    ) -> None:
        for sensor in matches:
            add_attribute_category(sensor["category"])
            for domain in sensor["domains"]:
                add_attribute_category(domain)
            recognized_sensors.append({
                "source_column": source_column,
                "sensor_id": sensor["id"],
                "unit": sensor["unit"],
                "category": sensor["category"],
                "domains": sensor["domains"],
            })
    known_units = {
        unit.casefold()
        for group in unit_dictionary.get("normalization", {}).values()
        if isinstance(group, dict)
        for unit in group
    }

    def append_unit_mapping(
        source_column: str,
        source_unit: str,
    ) -> None:
        try:
            normalized_unit = normalize_unit_label(source_unit)
        except ValueError:
            unit_mappings.append({
                "source_column": source_column,
                "source_unit": source_unit,
                "normalized_unit": "",
                "normalization_changed": False,
                "requires_review": True,
            })
            return
        if normalized_unit is None or (
            normalized_unit == source_unit
            and source_unit.casefold() not in known_units
        ):
            return
        unit_mappings.append({
            "source_column": source_column,
            "source_unit": source_unit,
            "normalized_unit": normalized_unit,
            "normalization_changed": normalized_unit != source_unit,
        })

    def semantic_units(column: str, row_index: Any) -> list[Any]:
        units: list[Any] = []
        from app.services.hardware_measurement_intelligence import unit_from_header

        header_unit = unit_from_header(column)
        if header_unit:
            units.append(header_unit)
        has_row_metric_structure = sensor_column is not None
        if has_row_metric_structure or len(numeric_columns) == 1:
            for unit_column in unit_columns:
                value = dataframe.at[row_index, unit_column]
                if not _is_missing_scalar(value) and str(value).strip():
                    units.append(value)
        if not units:
            embedded_unit = _embedded_unit(dataframe.at[row_index, column])
            if embedded_unit:
                units.append(embedded_unit)
        return units

    def semantic_context(
        row_index: Any,
        *,
        exclude_column: str | None = None,
    ) -> tuple[str, str]:
        context_values = []
        device_values = []
        for context_column in context_columns:
            if context_column == exclude_column:
                continue
            value = dataframe.at[row_index, context_column]
            if _is_missing_scalar(value) or not str(value).strip():
                continue
            text = str(value).strip()
            context_values.append(f"{context_column} {text}")
            normalized_context_column = _normalize_header(context_column)
            if (
                normalized_context_column in {
                    "device",
                    "device_name",
                    "component",
                    "hardware",
                    "product",
                    "product_name",
                    "model",
                }
                or normalized_context_column.endswith("_model")
            ):
                device_values.append(text)
        return " ".join(context_values), " ".join(device_values)

    guarded_semantic_columns = {
        str(column)
        for column in dataframe.columns
        if _semantic_rules_for_label(column)
    }
    for column in dataframe.columns:
        source = str(column)
        if source not in guarded_semantic_columns:
            continue
        record_sensor_matches(source, _match_sensors(source))
        mappings = []
        nonempty_rows = [
            row_index
            for row_index, value in dataframe[source].items()
            if not _is_missing_scalar(value) and str(value).strip()
        ]
        for row_index in nonempty_rows:
            context, device_context = semantic_context(
                row_index,
                exclude_column=source,
            )
            semantic = _resolve_semantic_attribute(
                source,
                semantic_units(source, row_index),
                context,
                device_context,
            )
            if semantic:
                semantic_mappings.append({
                    "source_column": source,
                    "source_row": int(row_index) + 2,
                    **semantic,
                })
                mappings.append(semantic)
        targets = {item["target_attribute"] for item in mappings}
        if nonempty_rows and len(mappings) == len(nonempty_rows) and len(targets) == 1:
            target = f"attributes.{next(iter(targets))}"
            column_mapping[source] = target
            category = attribute_categories.get(target.removeprefix("attributes."))
            add_attribute_category(category)
        else:
            unresolved_semantics.append({
                "source_column": source,
                "rule_ids": sorted({
                    rule["id"]
                    for rule, _ in _semantic_rules_for_label(source)
                }),
                "reason": (
                    "Required explicit unit dimension or hardware context "
                    "was missing, conflicting, or inconsistent."
                ),
                "mapping_method": "unresolved",
                "requires_review": True,
            })

    for column in dataframe.columns:
        source = str(column)
        if source in guarded_semantic_columns:
            continue
        sensor_matches = _match_sensors(source)
        target = alias_to_target.get(_normalize_header(source))
        if target is not None:
            column_mapping[source] = target
            if target.startswith("attributes."):
                attribute_id = target.removeprefix("attributes.")
                category = attribute_categories.get(attribute_id)
                add_attribute_category(category)
            record_sensor_matches(source, sensor_matches)
            continue

        normalized = _normalize_header(source).replace("_", " ")
        if sensor_matches:
            record_sensor_matches(source, sensor_matches)
        category = next(
            (
                str(item["id"])
                for item in _taxonomy_categories()
                if any(
                    _normalize_header(keyword).replace("_", " ") in normalized
                    for keyword in item["keywords"]
                )
            ),
            None,
        )
        if not sensor_matches:
            unknown_fields.append(
                _infer_unknown_field(source, dataframe[column], category)
            )
        if category is not None:
            add_attribute_category(category)

        header_unit = re.search(r"[\[(]([^\])]+)[\])]\s*$", source)
        if header_unit:
            append_unit_mapping(source, header_unit.group(1))
        elif re.search(r"(?:^|[_\s])(?:unit|units|uom)(?:$|[_\s])", source, re.I):
            observed_units = (
                dataframe[column]
                .dropna()
                .astype(str)
                .str.strip()
                .loc[lambda values: values.ne("")]
                .unique()[:20]
            )
            for observed_unit in observed_units:
                append_unit_mapping(source, observed_unit)

    if sensor_column is not None:
        sensor_values = (
            dataframe[sensor_column]
            .dropna()
            .astype(str)
            .str.strip()
        )
        sensor_values = sensor_values.loc[sensor_values.ne("")]
        has_hardware_sensor_labels = any(
            re.search(
                r"\b(cpu|processor|gpu|graphics|memory|ram|dram|ddr|"
                r"temperature|temp|thermal|voltage|fan|pump|power|"
                r"voltage|clock|rpm|nvme|disk|storage)\b",
                value.replace("_", " ").replace("-", " "),
                re.I,
            )
            for value in sensor_values
        )
        if has_hardware_sensor_labels:
            contextual_columns = {
                "attributes.sensor_value": (
                    "value",
                    "reading",
                    "sensor value",
                    "reading value",
                    "current",
                    "measurement value",
                ),
                "attributes.sensor.reading_unit": (
                    "unit",
                    "units",
                    "uom",
                    "reading unit",
                    "measurement unit",
                ),
                "attributes.hardware.device_label": (
                    "device",
                    "device name",
                    "component",
                ),
            }
            for target, candidate_names in contextual_columns.items():
                source = next(
                    (
                        normalized_columns[name]
                        for name in candidate_names
                        if name in normalized_columns
                    ),
                    None,
                )
                if source is None or source in column_mapping:
                    continue
                column_mapping[source] = target
                unknown_fields = [
                    field
                    for field in unknown_fields
                    if field["source_column"] != source
                ]
                category = attribute_categories.get(
                    target.removeprefix("attributes.")
                )
                add_attribute_category(category)
            mapped_categories.difference_update({"bus_connectivity", "monitoring"})
            mapped_categories.add("monitoring_telemetry")
            sensor_text = " ".join(sensor_values.tolist())
            category_patterns = {
                "cpu_processor": r"\b(cpu|processor|core|thread)\b",
                "gpu_graphics": r"\b(gpu|graphics|nvidia|geforce|radeon|vram)\b",
                "memory": r"\b(memory|ram|dram|ddr[0-9]?|lpddr|gddr|hbm)\b",
                "power_thermal": r"\b(temperature|temp|thermal|voltage|fan|pump|rpm|power)\b",
                "bus_connectivity": r"\b(pci(?:e)?|usb|thunderbolt|sata|sas|sdio)\b",
            }
            for category, pattern in category_patterns.items():
                if re.search(pattern, sensor_text, re.I):
                    mapped_categories.add(category)

            existing_sensor_labels = {
                (item.get("sensor_raw"), item.get("sensor_id"))
                for item in recognized_sensors
            }
            for sensor_label in sensor_values.unique():
                for sensor in _match_sensors(sensor_label):
                    sensor_key = (sensor_label, sensor["id"])
                    if sensor_key in existing_sensor_labels:
                        continue
                    recognized_sensors.append({
                        "source_column": sensor_column,
                        "sensor_raw": sensor_label,
                        "sensor_id": sensor["id"],
                        "unit": sensor["unit"],
                        "category": sensor["category"],
                        "domains": sensor["domains"],
                    })
                    for domain in sensor["domains"]:
                        add_attribute_category(domain)
                    existing_sensor_labels.add(sensor_key)

            for row_index, sensor_label in dataframe[sensor_column].items():
                if _is_missing_scalar(sensor_label) or not str(sensor_label).strip():
                    continue
                context, device_context = semantic_context(
                    row_index,
                    exclude_column=sensor_column,
                )
                semantic = _resolve_semantic_attribute(
                    sensor_label,
                    semantic_units(sensor_column, row_index),
                    context,
                    device_context,
                )
                if semantic:
                    semantic_mappings.append({
                        "source_column": sensor_column,
                        "source_value": str(sensor_label).strip(),
                        "source_row": int(row_index) + 2,
                        **semantic,
                    })
                    category = attribute_categories.get(
                        semantic["target_attribute"]
                    )
                    add_attribute_category(category)

    relationship_column = next(
        (
            normalized_columns[name]
            for name in ("device", "device name", "component", "hardware")
            if name in normalized_columns
        ),
        None,
    )
    semantic_relationships = []
    if sensor_column and relationship_column:
        for row_index, row in dataframe.iterrows():
            sensor_label = str(row[sensor_column]).strip()
            device_label = str(row[relationship_column]).strip()
            if not sensor_label or not device_label or sensor_label == "nan" or device_label == "nan":
                continue
            semantic_relationships.append({
                "from": {"type": "sensor", "label": sensor_label},
                "relation": "measures",
                "to": {"type": "hardware_device", "label": device_label},
                "status": "observed",
                "confidence": "high",
                "evidence": {
                    "columns": [sensor_column, relationship_column],
                    "source_row": int(row_index) + 2,
                },
            })

    from app.services.hardware_data_quality import (
        classify_value_state,
        validate_hardware_data_quality,
    )
    from app.services.hardware_measurement_intelligence import (
        normalize_measurement,
        unit_dimension,
        unit_from_header,
    )

    def semantic_data_type(attribute: dict[str, Any], target: str) -> str:
        value_kind = attribute.get("value_kind")
        if value_kind:
            return str(value_kind)
        if target.endswith("_version") or ".version" in target:
            return "version"
        if attribute.get("unit") or expected_measurement_dimension(
            target,
            attribute,
        ):
            return "measurement"
        primitive_type = str(attribute.get("data_type", "string"))
        if primitive_type in {"number", "integer"}:
            return "measurement"
        if primitive_type == "boolean":
            return "boolean"
        if primitive_type == "identifier":
            return "identifier"
        if primitive_type in {"object", "array"}:
            return "structured"
        return "categorical"

    def expected_measurement_dimension(
        target: str,
        attribute: dict[str, Any],
    ) -> str | None:
        declared_unit = attribute.get("unit")
        if declared_unit:
            dimension = unit_dimension(str(declared_unit))
            if dimension:
                return dimension
        normalized_target = target.casefold()
        for marker, dimension in (
            ("temperature", "temperature"),
            ("frequency", "frequency"),
            ("clock", "frequency"),
            ("power", "power"),
            ("tdp", "power"),
            ("voltage", "voltage"),
            ("current", "current"),
            ("fan_speed", "rotation"),
            ("pump_speed", "rotation"),
            ("capacity", "information"),
            ("vram_used", "information"),
            ("data_rate", "data_rate"),
            ("system_speed", "data_rate"),
            ("bandwidth", "data_rate"),
            ("percentage", "percentage"),
            ("utilization", "percentage"),
            ("percent", "percentage"),
        ):
            if marker in normalized_target:
                return dimension
        return None

    column_semantics: list[dict[str, Any]] = []
    measurement_normalizations: list[dict[str, Any]] = []
    unit_mapping_keys = {
        (item["source_column"], item["source_unit"])
        for item in unit_mappings
    }
    contextual_columns = {
        str(item["source_column"])
        for item in semantic_mappings
        if item.get("source_column")
    }
    device_id_column = next(
        (
            str(column)
            for column in dataframe.columns
            if _normalize_header(column) in {
                "device_id",
                "hardware_device_id",
                "asset_id",
            }
        ),
        None,
    )
    source_record_id_column = next(
        (
            str(column)
            for column in dataframe.columns
            if _normalize_header(column) in {"record_id", "event_id"}
        ),
        None,
    )
    for source, mapped_target in column_mapping.items():
        target = mapped_target.removeprefix("attributes.")
        attribute = attribute_metadata.get(target, {})
        data_type = semantic_data_type(attribute, target)
        expected_dimension = expected_measurement_dimension(target, attribute)
        source_unit = unit_from_header(source)
        mapping_method = (
            "contextual_rule"
            if source in contextual_columns
            else "semantic_alias"
        )
        column_semantics.append({
            "source_column": source,
            "canonical_field": target,
            "entity": _semantic_entity(
                target,
                str(attribute.get("category", "")),
            ),
            "data_type": data_type,
            "value_type": str(attribute.get("data_type", "unknown")),
            "unit": source_unit,
            "canonical_unit": attribute.get("unit"),
            "confidence": 0.99 if mapping_method == "contextual_rule" else 0.98,
            "mapping_method": mapping_method,
            "requires_review": False,
        })
        if source_unit and (source, source_unit) not in unit_mapping_keys:
            append_unit_mapping(source, source_unit)
            unit_mapping_keys.add((source, source_unit))
        if data_type != "measurement":
            continue
        for row_position, (row_index, raw_value) in enumerate(
            dataframe[source].items()
        ):
            if classify_value_state(raw_value) != "present":
                continue
            if (
                sensor_column
                and target == "sensor_value"
                and not _match_sensors(
                    str(dataframe.at[row_index, sensor_column])
                )
            ):
                continue
            row_unit = source_unit
            if row_unit is None and (sensor_column or len(numeric_columns) == 1):
                for unit_column in unit_columns:
                    candidate = dataframe.at[row_index, unit_column]
                    if not _is_missing_scalar(candidate) and str(candidate).strip():
                        row_unit = str(candidate).strip()
                        break
            normalized = normalize_measurement(
                raw_value,
                row_unit,
                expected_dimension=expected_dimension,
            )
            if normalized["status"] == "invalid_numeric":
                measurement_normalizations.append({
                    **normalized,
                    "source_column": source,
                    "source_row": row_position + 2,
                    "canonical_field": target,
                })
                continue
            if (
                normalized["status"] == "missing_unit"
                and normalized["numeric_value"] is None
            ):
                continue
            measurement_normalizations.append({
                **normalized,
                "source_column": source,
                "source_row": row_position + 2,
                "canonical_field": target,
                "device_id": (
                    str(dataframe.iloc[row_position][device_id_column]).strip()
                    if device_id_column
                    and not _is_missing_scalar(
                        dataframe.iloc[row_position][device_id_column]
                    )
                    else None
                ),
                "source_record_id": (
                    str(dataframe.iloc[row_position][source_record_id_column]).strip()
                    if source_record_id_column
                    and not _is_missing_scalar(
                        dataframe.iloc[row_position][source_record_id_column]
                    )
                    else None
                ),
                "sensor_raw": (
                    str(dataframe.iloc[row_position][sensor_column]).strip()
                    if sensor_column
                    and not _is_missing_scalar(
                        dataframe.iloc[row_position][sensor_column]
                    )
                    else None
                ),
                "device_label": (
                    str(dataframe.iloc[row_position][relationship_column]).strip()
                    if relationship_column
                    and not _is_missing_scalar(
                        dataframe.iloc[row_position][relationship_column]
                    )
                    and str(
                        dataframe.iloc[row_position][relationship_column]
                    ).strip()
                    else None
                ),
            })

    for item in semantic_mappings:
        if "confidence" in item and isinstance(item["confidence"], str):
            item["confidence_level"] = item["confidence"]
            item["confidence"] = 0.99

    hardware_data_quality = validate_hardware_data_quality(
        dataframe,
        column_mapping=column_mapping,
        column_semantics=column_semantics,
        measurement_normalizations=measurement_normalizations,
        reference_context=reference_context,
    )
    taxonomy_profile = _taxonomy_profile(dataframe)
    return {
        "schema_version": "1.0.0",
        "rule_versions": {
            "semantic_mapping": load_knowledge_json(
                "dictionaries/semantic_attribute_rules.json"
            ).get("version", "unversioned"),
            "unit_normalization": unit_dictionary.get("version", "unversioned"),
            "hardware_data_quality": hardware_data_quality.get(
                "rule_version",
                "unversioned",
            ),
        },
        "raw_columns": [str(column) for column in dataframe.columns],
        "column_mapping": column_mapping,
        "unknown_fields": unknown_fields,
        "hardware_categories": sorted(mapped_categories),
        "recognized_sensors": recognized_sensors,
        "semantic_mappings": semantic_mappings,
        "unresolved_semantics": unresolved_semantics,
        "column_semantics": column_semantics,
        "taxonomy": taxonomy_profile,
        "semantic_relationships": semantic_relationships,
        "unit_mappings": unit_mappings,
        "measurement_normalizations": measurement_normalizations,
        "data_quality": hardware_data_quality,
        "row_count": len(dataframe.index),
        "raw_values_preserved": True,
    }


def normalize_unit_label(unit: str | None) -> str | None:
    if unit is None:
        return None
    value = unit.strip()
    if not value:
        return None
    data = load_knowledge_json("dictionaries/unit_dictionary.json")
    normalization = data.get("normalization")
    if not isinstance(normalization, dict):
        raise ValueError("Unit dictionary must define a normalization object.")
    exact_matches = {
        canonical
        for unit_aliases in normalization.values()
        if isinstance(unit_aliases, dict)
        for canonical in unit_aliases
        if value == canonical
    }
    if len(exact_matches) == 1:
        return next(iter(exact_matches))
    normalized = value.casefold()
    matches = {
        canonical
        for unit_aliases in normalization.values()
        if isinstance(unit_aliases, dict)
        for canonical, aliases in unit_aliases.items()
        if normalized == canonical.casefold()
        or (
            isinstance(aliases, list)
            and normalized in {str(alias).casefold() for alias in aliases}
        )
    }
    if len(matches) > 1:
        raise ValueError(f"Ambiguous hardware unit alias: {unit}")
    return next(iter(matches)) if matches else value
