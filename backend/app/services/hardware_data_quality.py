from __future__ import annotations

import re
from typing import Any

import pandas as pd


_VALUE_STATE_ALIASES = {
    "null": {"null", "none", "nan"},
    "not_applicable": {
        "not applicable",
        "not_applicable",
        "not-applicable",
        "n/a",
    },
    "unknown": {"unknown", "unk", "na"},
    "invalid": {"invalid", "malformed"},
    "not_measured": {"not measured", "not_measured", "not-measured"},
}
_DEVICE_ID_HEADERS = {
    "device id",
    "hardware device id",
    "asset id",
    "serial number",
}
_EVENT_ID_HEADERS = {"event id", "event identifier"}
_TIMESTAMP_HEADER = re.compile(
    r"\b(timestamp|observed at|observation time|collected at|collection time|"
    r"event timestamp|event time|occurred at|"
    r"snapshot date|snapshot time|reading time|measurement time)\b",
    re.I,
)
_EXPECTED_ENTITY_FIELDS = {
    "cpu": ("cpu_model",),
    "gpu": ("gpu_model",),
    "system_memory": ("memory.system_capacity",),
    "storage": ("storage_model",),
}


def _normalized_header(value: Any) -> str:
    return re.sub(
        r"[\W]+",
        " ",
        str(value).strip().casefold().replace("_", " "),
    ).strip()


def _is_timestamp_header(value: Any) -> bool:
    header = _normalized_header(value)
    if header in {"bios date", "bios release date", "firmware date"}:
        return False
    return bool(_TIMESTAMP_HEADER.search(header)) or header in {
        "date",
        "datetime",
        "time",
        "observed date",
        "collection date",
    }


def _missing(value: Any) -> bool:
    if value is None or (
        pd.api.types.is_scalar(value) and bool(pd.isna(value))
    ):
        return True
    return isinstance(value, str) and not value.strip()


def _evidence_value(value: Any) -> Any:
    if _missing(value):
        return None
    if hasattr(value, "item") and callable(value.item):
        return value.item()
    if hasattr(value, "isoformat") and callable(value.isoformat):
        return value.isoformat()
    return value


def classify_value_state(value: Any) -> str:
    if _missing(value):
        return "null"
    if isinstance(value, str):
        text = value.strip().casefold()
        for state, aliases in _VALUE_STATE_ALIASES.items():
            if text in aliases:
                return state
    return "present"


def _quality_group(
    status: str,
    findings: list[dict[str, Any]],
    **details: Any,
) -> dict[str, Any]:
    return {
        "status": status,
        "finding_count": len(findings),
        "findings": findings,
        **details,
    }


def validate_hardware_data_quality(
    dataframe: pd.DataFrame,
    *,
    column_mapping: dict[str, str],
    column_semantics: list[dict[str, Any]],
    measurement_normalizations: list[dict[str, Any]],
    reference_context: dict[str, Any] | None = None,
) -> dict[str, Any]:
    rows = len(dataframe.index)
    semantic_by_target: dict[str, list[str]] = {}
    entity_by_target: dict[str, str] = {}
    for item in column_semantics:
        target = str(item.get("canonical_field", ""))
        source = str(item.get("source_column", ""))
        if target and source:
            semantic_by_target.setdefault(target, []).append(source)
            entity_by_target[target] = str(item.get("entity", ""))

    states: dict[str, int] = {
        "null": 0,
        "not_applicable": 0,
        "unknown": 0,
        "invalid": 0,
        "not_measured": 0,
        "present": 0,
    }
    completeness_findings: list[dict[str, Any]] = []
    completeness_fields: list[dict[str, Any]] = []
    metric_name_column = next(
        (
            str(column)
            for column in dataframe.columns
            if _normalized_header(column) == "metric name"
        ),
        None,
    )
    metric_value_column = next(
        (
            str(column)
            for column in dataframe.columns
            if _normalized_header(column) == "metric value"
        ),
        None,
    )
    for source, target in column_mapping.items():
        if source not in dataframe.columns:
            continue
        field_states = {
            "null": 0,
            "not_applicable": 0,
            "unknown": 0,
            "invalid": 0,
            "not_measured": 0,
            "present": 0,
        }
        states_for_column = []
        for position, value in enumerate(dataframe[source].tolist()):
            state = classify_value_state(value)
            if (
                state == "null"
                and _normalized_header(source) == "metric unit"
                and metric_name_column
                and metric_value_column
                and classify_value_state(
                    dataframe.iloc[position][metric_value_column]
                ) == "present"
                and pd.isna(
                    pd.to_numeric(
                        dataframe.iloc[position][metric_value_column],
                        errors="coerce",
                    )
                )
            ):
                state = "not_applicable"
            states_for_column.append(state)
            field_states[state] += 1
            states[state] += 1
        completeness_fields.append({
            "source_column": str(source),
            "canonical_field": str(target).removeprefix("attributes."),
            "row_count": rows,
            "value_states": field_states,
        })
        if field_states["null"]:
            missing_positions = [
                position
                for position, state in enumerate(states_for_column)
                if state == "null"
            ]
            event_id_column = next(
                (
                    str(column)
                    for column in dataframe.columns
                    if _normalized_header(column) in _EVENT_ID_HEADERS
                ),
                None,
            )
            completeness_findings.append({
                "type": "missing_values",
                "source_column": str(source),
                "canonical_field": str(target).removeprefix("attributes."),
                "count": field_states["null"],
                "source_rows": [position + 2 for position in missing_positions],
                "evidence": [
                    {
                        "source_filename": dataframe.attrs.get(
                            "source_filename"
                        ),
                        "source_row": position + 2,
                        "source_column": str(source),
                        "raw_value": _evidence_value(
                            dataframe.iloc[position][source]
                        ),
                        "record_id": _evidence_value(
                            dataframe.iloc[position][event_id_column]
                        )
                        if event_id_column
                        else None,
                    }
                    for position in missing_positions
                ],
            })

    mapped_targets = {
        target.removeprefix("attributes.")
        for target in column_mapping.values()
    }
    present_entities = set(entity_by_target.values())
    for entity, expected_targets in _EXPECTED_ENTITY_FIELDS.items():
        if entity not in present_entities:
            continue
        for target in expected_targets:
            if target not in mapped_targets:
                completeness_fields.append({
                    "source_column": None,
                    "canonical_field": target,
                    "row_count": rows,
                    "value_states": {
                        "null": rows,
                        "not_applicable": 0,
                        "unknown": 0,
                        "invalid": 0,
                        "not_measured": 0,
                        "present": 0,
                    },
                })
                completeness_findings.append({
                    "type": "missing_column",
                    "canonical_field": target,
                    "count": rows,
                })

    validity_findings = []
    for item in measurement_normalizations:
        status = item.get("status")
        if status in {
            "invalid_numeric",
            "invalid_conversion",
            "incompatible_unit",
            "conflicting_units",
            "ambiguous_unit",
            "unsupported_unit",
        }:
            validity_findings.append({
                "type": status,
                "severity": (
                    "error"
                    if status in {"invalid_numeric", "invalid_conversion"}
                    else "warning"
                ),
                "source_column": item.get("source_column"),
                "source_row": item.get("source_row"),
                "canonical_field": item.get("canonical_field"),
                "raw_value": item.get("raw_value"),
                "raw_unit": item.get("raw_unit"),
            })
        if status == "normalized" and item.get("normalized_value") is not None:
            canonical_field = str(item.get("canonical_field", ""))
            value = float(item["normalized_value"])
            if (
                item.get("unit_dimension") == "temperature"
                and value < -273.15
            ):
                validity_findings.append({
                    "type": "temperature_below_absolute_zero",
                    "severity": "error",
                    "source_column": item.get("source_column"),
                    "source_row": item.get("source_row"),
                    "canonical_field": canonical_field,
                    "raw_value": item.get("raw_value"),
                    "normalized_value": value,
                    "normalized_unit": item.get("normalized_unit"),
                })
            elif (
                item.get("unit_dimension") == "temperature"
                and value > 200
            ):
                validity_findings.append({
                    "type": "temperature_outside_screening_range",
                    "severity": "warning",
                    "source_column": item.get("source_column"),
                    "source_row": item.get("source_row"),
                    "canonical_field": canonical_field,
                    "raw_value": item.get("raw_value"),
                    "normalized_value": value,
                    "normalized_unit": item.get("normalized_unit"),
                    "message": (
                        "Temperature is beyond the generic screening range; "
                        "verify sensor range and reported units."
                    ),
                })
            elif (
                item.get("unit_dimension") == "percentage"
                and not 0 <= value <= 100
            ):
                validity_findings.append({
                    "type": "percentage_out_of_range",
                    "severity": "error",
                    "source_column": item.get("source_column"),
                    "source_row": item.get("source_row"),
                    "canonical_field": canonical_field,
                    "raw_value": item.get("raw_value"),
                    "normalized_value": value,
                    "normalized_unit": item.get("normalized_unit"),
                })

    consistency_findings = []
    gpu_model_columns = semantic_by_target.get("gpu_model", [])
    gpu_measurement_columns = [
        source
        for target, sources in semantic_by_target.items()
        if target in {
            "gpu_temperature",
            "gpu.vram_capacity",
            "gpu.vram_used",
            "memory.vram_capacity",
        }
        for source in sources
    ]
    if gpu_model_columns and gpu_measurement_columns:
        for position, (_, row) in enumerate(dataframe.iterrows()):
            has_gpu_measurement = any(
                classify_value_state(row[source]) == "present"
                for source in gpu_measurement_columns
            )
            has_gpu_model = any(
                classify_value_state(row[source]) == "present"
                for source in gpu_model_columns
            )
            if has_gpu_measurement and not has_gpu_model:
                consistency_findings.append({
                    "type": "gpu_measurement_without_gpu_identity",
                    "severity": "warning",
                    "source_row": position + 2,
                    "source_columns": gpu_measurement_columns + gpu_model_columns,
                    "message": (
                        "GPU measurement is present while an explicit GPU model "
                        "field is empty; verify whether the device identity is "
                        "available elsewhere."
                    ),
                })

    event_id_column = next(
        (
            str(column)
            for column in dataframe.columns
            if _normalized_header(column) in _EVENT_ID_HEADERS
        ),
        None,
    )
    identifier_column = event_id_column or next(
        (
            str(column)
            for column in dataframe.columns
            if _normalized_header(column) in _DEVICE_ID_HEADERS
        ),
        None,
    )
    timestamp_columns = [
        str(column)
        for column in dataframe.columns
        if _is_timestamp_header(column)
    ]
    uniqueness_findings = []
    duplicate_count = 0
    if identifier_column:
        values = dataframe[identifier_column].astype("string").str.strip()
        if event_id_column:
            duplicate_mask = (
                values.notna()
                & values.ne("")
                & values.str.casefold().ne("nan")
                & values.duplicated(keep="first")
            )
            duplicate_type = "duplicate_event_identifier"
        elif timestamp_columns:
            observation_times = pd.to_datetime(
                dataframe[timestamp_columns[0]],
                errors="coerce",
                utc=True,
            )
            unique_keys = pd.Series(
                [
                    (
                        f"{values.iloc[position]}\0"
                        f"{observation_times.iloc[position].isoformat()}"
                        if pd.notna(values.iloc[position])
                        and str(values.iloc[position]).strip()
                        and pd.notna(observation_times.iloc[position])
                        else None
                    )
                    for position in range(rows)
                ],
                dtype="string",
            )
            duplicate_mask = (
                unique_keys.notna() & unique_keys.duplicated(keep="first")
            )
            duplicate_type = "duplicate_device_observation"
        else:
            duplicate_mask = values.notna() & values.ne("") & values.duplicated(
                keep="first"
            )
            duplicate_type = "duplicate_device_identifier"
        duplicate_count = int(duplicate_mask.sum())
        for position, duplicate in enumerate(duplicate_mask.tolist()):
            if not duplicate:
                continue
            uniqueness_findings.append({
                "type": duplicate_type,
                "severity": "error",
                "source_column": identifier_column,
                "source_row": position + 2,
                "raw_value": str(
                    dataframe.iloc[position][identifier_column]
                ).strip(),
            })

    reference_context = reference_context or {}
    dataset_plant_ids = reference_context.get("dataset_plant_ids")
    plant_column = next(
        (
            str(column)
            for column in dataframe.columns
            if _normalized_header(column) in {"plant id", "plant"}
        ),
        None,
    )
    if not isinstance(dataset_plant_ids, list) and plant_column:
        dataset_plant_ids = [
            str(value).strip()
            for value in dataframe[plant_column].tolist()
            if classify_value_state(value) == "present"
        ]
    valid_plant_ids = reference_context.get("valid_plant_ids")
    if isinstance(dataset_plant_ids, list) and isinstance(valid_plant_ids, list):
        valid_ids = {str(value) for value in valid_plant_ids}
        referential_findings = [
            {
                "type": "unknown_plant_reference",
                "severity": "error",
                "plant_id": str(value),
            }
            for value in dataset_plant_ids
            if str(value) not in valid_ids
        ]
        referential_status = (
            "issues_detected" if referential_findings else "passed"
        )
    else:
        referential_findings = []
        referential_status = "not_evaluated"

    temporal_findings = []
    timestamped_observation_count = 0
    invalid_timestamp_count = 0
    if timestamp_columns:
        timestamp_column = timestamp_columns[0]
        parsed = pd.to_datetime(
            dataframe[timestamp_column],
            errors="coerce",
            utc=True,
        )
        timestamped_observation_count = int(parsed.notna().sum())
        for position, (_, value) in enumerate(dataframe[timestamp_column].items()):
            if (
                classify_value_state(value) == "present"
                and pd.isna(parsed.iloc[position])
            ):
                invalid_timestamp_count += 1
                temporal_findings.append({
                    "type": "invalid_timestamp",
                    "severity": "warning",
                    "source_column": timestamp_column,
                    "source_row": position + 2,
                    "raw_value": str(value),
                })
        device_groups: dict[str, list[int]] = {}
        for position in range(rows):
            device_id = (
                str(dataframe.iloc[position][identifier_column]).strip()
                if identifier_column
                and classify_value_state(
                    dataframe.iloc[position][identifier_column]
                ) == "present"
                else "__all__"
            )
            device_groups.setdefault(device_id, []).append(position)
        for device_id, positions in device_groups.items():
            group_times = parsed.iloc[positions]
            duplicate_timestamps = (
                group_times.notna() & group_times.duplicated(keep=False)
            )
            for local_position, duplicate in enumerate(
                duplicate_timestamps.tolist()
            ):
                if duplicate:
                    position = positions[local_position]
                    temporal_findings.append({
                        "type": "duplicate_timestamp",
                        "severity": "warning",
                        "source_column": timestamp_column,
                        "source_row": position + 2,
                        "raw_value": str(
                            dataframe.iloc[position][timestamp_column]
                        ),
                    })
            out_of_order_positions = [
                positions[index] + 2
                for index in range(1, len(positions))
                if (
                    pd.notna(parsed.iloc[positions[index]])
                    and pd.notna(parsed.iloc[positions[index - 1]])
                    and parsed.iloc[positions[index]]
                    < parsed.iloc[positions[index - 1]]
                )
            ]
            if out_of_order_positions:
                temporal_findings.append({
                    "type": "timestamps_out_of_order",
                    "severity": "warning",
                    "source_column": timestamp_column,
                    "device_id": None if device_id == "__all__" else device_id,
                    "source_rows": out_of_order_positions,
                })

    def group_status(findings: list[dict[str, Any]]) -> str:
        return "issues_detected" if findings else "passed"

    all_findings = (
        completeness_findings
        + validity_findings
        + consistency_findings
        + uniqueness_findings
        + referential_findings
        + temporal_findings
    )
    return {
        "schema_version": "1.0.0",
        "rule_version": "1.0.0",
        "status": "issues_detected" if all_findings else "passed",
        "row_count": rows,
        "value_state_counts": states,
        "value_state_counting_basis": (
            "Counts are across mapped attribute cells, not distinct rows."
        ),
        "completeness": _quality_group(
            group_status(completeness_findings),
            completeness_findings,
            fields=completeness_fields,
        ),
        "validity": _quality_group(
            group_status(validity_findings),
            validity_findings,
        ),
        "consistency": _quality_group(
            group_status(consistency_findings),
            consistency_findings,
        ),
        "uniqueness": _quality_group(
            group_status(uniqueness_findings),
            uniqueness_findings,
            duplicate_count=duplicate_count,
        ),
        "referential_integrity": _quality_group(
            referential_status,
            referential_findings,
            evaluated=referential_status != "not_evaluated",
            reason=(
                None
                if referential_status != "not_evaluated"
                else "Plant reference context was not provided."
            ),
        ),
        "temporal_integrity": _quality_group(
            group_status(temporal_findings)
            if timestamp_columns
            else "not_evaluated",
            temporal_findings,
            evaluated=bool(timestamp_columns),
            timestamp_column=timestamp_columns[0] if timestamp_columns else None,
            timestamped_observation_count=timestamped_observation_count,
            invalid_timestamp_count=invalid_timestamp_count,
            reason=(
                None
                if timestamp_columns
                else "No explicit observation or snapshot timestamp column exists."
            ),
        ),
    }
