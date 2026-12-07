from __future__ import annotations

import hashlib
import re
import unicodedata
from pathlib import Path
from typing import Any

import pandas as pd


_KEY_COLUMN = re.compile(
    r"(?:^|_)(?:id|key|code|serial|uuid|asset_tag|device_id|host_id|"
    r"component_id|product_id|batch_id)(?:$|_)",
)
_TIME_COLUMN = re.compile(
    r"(?:^|_)(?:date|time|timestamp|observed|ingested|collected)(?:_|$)",
    re.IGNORECASE,
)
_NON_OBSERVATION_DATES = {
    "inventory_date",
    "bios_date",
    "firmware_date",
}
_HARDWARE_DOMAIN = re.compile(
    r"\b(cpu|processor|gpu|graphics|memory|ram|storage|nvme|ssd|"
    r"hardware|firmware|pcie|sensor|temperature|fan|voltage|power)\b",
    re.IGNORECASE,
)
_MANUFACTURING_DOMAIN = re.compile(
    r"\b(production|quantity|output|defects|downtime|batch|supplier)\b",
    re.IGNORECASE,
)
_MEASUREMENT_COLUMN = re.compile(
    r"\b(temperature|temp|fan|rpm|voltage|power|utilization|sensor|reading)\b",
    re.IGNORECASE,
)
_BENCHMARK_COLUMN = re.compile(
    r"\b(benchmark|score|fps|throughput|latency)\b",
    re.IGNORECASE,
)


def _normalize_header(value: Any) -> str:
    decomposed = unicodedata.normalize("NFKD", str(value).casefold())
    ascii_text = "".join(
        char for char in decomposed
        if not unicodedata.combining(char)
    )
    return re.sub(r"[^a-z0-9]+", "_", ascii_text).strip("_")


def _is_missing(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False


def _timezone_status(values: list[Any]) -> str:
    tokens = [
        bool(re.search(r"(?:[Zz]|[+-]\d{2}:?\d{2})$", str(value).strip()))
        for value in values
        if not _is_missing(value) and str(value).strip()
    ]
    return (
        "explicit"
        if tokens and all(tokens)
        else "mixed"
        if any(tokens)
        else "missing"
        if tokens
        else "not_available"
    )


def _key_columns(dataframe: pd.DataFrame) -> list[dict[str, Any]]:
    columns = []
    normalized_names = [
        _normalize_header(column)
        for column in dataframe.columns
    ]
    for column_index, column in enumerate(dataframe.columns):
        normalized = _normalize_header(column)
        if (
            not _KEY_COLUMN.search(normalized)
            or normalized_names.count(normalized) > 1
        ):
            continue
        values = [
            str(value).strip()
            for value in dataframe.iloc[:, column_index].tolist()
            if not _is_missing(value) and str(value).strip()
        ]
        distinct_count = len(set(values))
        columns.append({
            "source_column": str(column),
            "normalized_name": normalized,
            "values": values,
            "distinct_count": distinct_count,
            "duplicate_count": len(values) - distinct_count,
            "missing_count": len(dataframe.index) - len(values),
            "unique_ratio": (
                distinct_count / len(values)
                if values
                else 0.0
            ),
        })
    return columns


def _is_temporal_column(column: Any) -> bool:
    normalized = _normalize_header(column)
    return (
        normalized not in _NON_OBSERVATION_DATES
        and bool(_TIME_COLUMN.search(normalized))
    )


def _distinct_count(series: pd.Series) -> int:
    populated = [
        value
        for value in series.tolist()
        if not _is_missing(value)
    ]
    try:
        return int(pd.Series(populated).nunique(dropna=True))
    except TypeError:
        return len({
            repr(value)
            for value in populated
        })


def _unique_column(
    dataframe: pd.DataFrame,
    normalized_name: str,
) -> tuple[str, int] | None:
    matches = [
        (str(column), index)
        for index, column in enumerate(dataframe.columns)
        if _normalize_header(column) == normalized_name
    ]
    return matches[0] if len(matches) == 1 else None


def _temporal_summary(dataframe: pd.DataFrame) -> dict[str, Any]:
    candidates = [
        (index, str(column))
        for index, column in enumerate(dataframe.columns)
        if _is_temporal_column(column)
        and sum(
            _normalize_header(candidate) == _normalize_header(column)
            for candidate in dataframe.columns
        ) == 1
    ]
    selected_column: str | None = None
    selected_values: pd.Series | None = None
    valid_raw_values: list[str] = []
    invalid_timestamp_count = 0
    invalid_only_column: str | None = None
    for column_index, column in candidates:
        try:
            values = pd.to_datetime(
                dataframe.iloc[:, column_index],
                format="mixed",
                errors="coerce",
                utc=True,
            )
        except (TypeError, ValueError, OverflowError):
            continue
        valid = values.dropna()
        raw_values = [
            str(value).strip()
            for value in dataframe.iloc[:, column_index].tolist()
            if not _is_missing(value) and str(value).strip()
        ]
        if valid.empty:
            if raw_values and invalid_only_column is None:
                invalid_only_column = column
            continue
        selected_column = column
        selected_values = valid
        valid_raw_values = [
            str(value).strip()
            for value, parsed_value in zip(
                dataframe.iloc[:, column_index].tolist(),
                values.tolist(),
            )
            if not _is_missing(value)
            and str(value).strip()
            and not pd.isna(parsed_value)
        ]
        invalid_timestamp_count = len(raw_values) - len(valid_raw_values)
        break
    if selected_column is None or selected_values is None:
        return {
            "timestamp_columns": (
                [invalid_only_column] if invalid_only_column else []
            ),
            "timezone_status": "not_available",
            "start_utc": None,
            "end_utc": None,
            "start_local_or_unknown": None,
            "end_local_or_unknown": None,
            "median_sampling_interval_seconds": None,
            "valid_timestamp_count": 0,
            "invalid_timestamp_count": (
                sum(
                    1
                    for column_index, column in candidates
                    if column == invalid_only_column
                    for value in dataframe.iloc[:, column_index].tolist()
                    if not _is_missing(value) and str(value).strip()
                )
                if invalid_only_column
                else 0
            ),
            "ingest_lag": {
                "status": "not_available",
                "median_seconds": None,
                "negative_lag_count": None,
            },
        }
    ordered = selected_values.sort_values().drop_duplicates()
    intervals = ordered.diff().dropna().dt.total_seconds()
    observed_column = _unique_column(dataframe, "observed_at") or _unique_column(
        dataframe,
        "observed_time",
    )
    ingested_column = _unique_column(dataframe, "ingested_at") or _unique_column(
        dataframe,
        "ingestion_time",
    )
    ingest_lag_summary: dict[str, Any] = {
        "status": "not_available",
        "median_seconds": None,
        "negative_lag_count": None,
    }
    if observed_column and ingested_column:
        observed_values = dataframe.iloc[:, observed_column[1]].tolist()
        ingested_values = dataframe.iloc[:, ingested_column[1]].tolist()
        if (
            _timezone_status(observed_values) == "explicit"
            and _timezone_status(ingested_values) == "explicit"
        ):
            try:
                observed = pd.to_datetime(
                    dataframe.iloc[:, observed_column[1]],
                    format="mixed",
                    errors="coerce",
                    utc=True,
                )
                ingested = pd.to_datetime(
                    dataframe.iloc[:, ingested_column[1]],
                    format="mixed",
                    errors="coerce",
                    utc=True,
                )
            except (TypeError, ValueError, OverflowError):
                ingest_lag_summary["status"] = "invalid_timestamp_values"
            else:
                lags = (ingested - observed).dt.total_seconds().dropna()
                ingest_lag_summary = {
                    "status": (
                        "measured" if not lags.empty else "insufficient_data"
                    ),
                    "median_seconds": (
                        float(lags.median()) if not lags.empty else None
                    ),
                    "negative_lag_count": int((lags < 0).sum()),
                }
        else:
            ingest_lag_summary["status"] = "timezone_unknown"
    timezone_status = _timezone_status(valid_raw_values)
    has_explicit_timezone = timezone_status == "explicit"
    return {
        "timestamp_columns": [selected_column],
        "primary_timestamp_column": selected_column,
        "timezone_status": timezone_status,
        "start_utc": (
            ordered.iloc[0].isoformat()
            if has_explicit_timezone
            else None
        ),
        "end_utc": (
            ordered.iloc[-1].isoformat()
            if has_explicit_timezone
            else None
        ),
        "start_local_or_unknown": (
            None
            if has_explicit_timezone
            else min(valid_raw_values)
            if valid_raw_values
            else None
        ),
        "end_local_or_unknown": (
            None
            if has_explicit_timezone
            else max(valid_raw_values)
            if valid_raw_values
            else None
        ),
        "median_sampling_interval_seconds": (
            float(intervals.median()) if not intervals.empty else None
        ),
        "valid_timestamp_count": len(valid_raw_values),
        "invalid_timestamp_count": invalid_timestamp_count,
        "ingest_lag": ingest_lag_summary,
    }


def _dataset_relationships(
    datasets: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    relationships = []
    for left_index, left in enumerate(datasets):
        for right in datasets[left_index + 1:]:
            for left_table in left["_tables"]:
                for right_table in right["_tables"]:
                    for left_key in left_table["_key_columns"]:
                        for right_key in right_table["_key_columns"]:
                            if left_key["normalized_name"] != right_key["normalized_name"]:
                                continue
                            left_values = left_key["values"]
                            right_values = right_key["values"]
                            left_set = set(left_values)
                            right_set = set(right_values)
                            overlap = left_set & right_set
                            left_unique = bool(left_values) and not left_key[
                                "duplicate_count"
                            ]
                            right_unique = bool(right_values) and not right_key[
                                "duplicate_count"
                            ]
                            if left_unique and right_unique:
                                parent, reference = left, right
                                parent_table, reference_table = (
                                    left_table,
                                    right_table,
                                )
                                parent_key, reference_key = left_key, right_key
                                parent_values, reference_values = (
                                    left_set,
                                    right_values,
                                )
                                cardinality = "one_to_one"
                            elif left_unique:
                                parent, reference = left, right
                                parent_table, reference_table = (
                                    left_table,
                                    right_table,
                                )
                                parent_key, reference_key = left_key, right_key
                                parent_values, reference_values = (
                                    left_set,
                                    right_values,
                                )
                                cardinality = "one_to_many"
                            elif right_unique:
                                parent, reference = right, left
                                parent_table, reference_table = (
                                    right_table,
                                    left_table,
                                )
                                parent_key, reference_key = right_key, left_key
                                parent_values, reference_values = (
                                    right_set,
                                    left_values,
                                )
                                cardinality = "one_to_many"
                            else:
                                parent, reference = left, right
                                parent_table, reference_table = (
                                    left_table,
                                    right_table,
                                )
                                parent_key, reference_key = left_key, right_key
                                parent_values, reference_values = (
                                    left_set,
                                    right_values,
                                )
                                cardinality = "many_to_many"
                            distinct_reference_values = list(
                                dict.fromkeys(reference_values)
                            )
                            unmatched = [
                                value
                                for value in distinct_reference_values
                                if value not in parent_values
                            ]
                            match_rate = (
                                (
                                    len(distinct_reference_values)
                                    - len(unmatched)
                                )
                                / len(distinct_reference_values)
                                if distinct_reference_values
                                else 0.0
                            )
                            missing_keys = (
                                parent_key["missing_count"]
                                + reference_key["missing_count"]
                            )
                            status = (
                                "validated"
                                if bool(overlap)
                                and not unmatched
                                and not missing_keys
                                else "partial_match"
                                if bool(overlap)
                                else "unmatched"
                            )
                            relationship = {
                                "source_dataset_id": parent["dataset_id"],
                                "source_filename": parent["filename"],
                                "source_table": parent_table["source_table"],
                                "source_sheet": parent_table["source_sheet"],
                                "source_column": parent_key["source_column"],
                                "target_dataset_id": reference["dataset_id"],
                                "target_filename": reference["filename"],
                                "target_table": reference_table["source_table"],
                                "target_sheet": reference_table["source_sheet"],
                                "target_column": reference_key["source_column"],
                                "relationship_type": "shared_key",
                                "status": status,
                                "cardinality": cardinality,
                                "matched_distinct_values": len(overlap),
                                "unmatched_reference_values": len(unmatched),
                                "unmatched_reference_samples": unmatched[:10],
                                "source_duplicate_key_count": parent_key[
                                    "duplicate_count"
                                ],
                                "target_duplicate_key_count": reference_key[
                                    "duplicate_count"
                                ],
                                "source_missing_key_count": parent_key[
                                    "missing_count"
                                ],
                                "target_missing_key_count": reference_key[
                                    "missing_count"
                                ],
                                "match_rate": round(match_rate, 6),
                                "automatic_join_performed": False,
                                "evidence": [
                                    "matching normalized identifier column names",
                                    "distinct key overlap measured per source table",
                                    "key cardinality and unmatched values measured",
                                    "blank key values excluded and reported",
                                ],
                            }
                            relationships.append(relationship)
    return relationships


def _temporal_alignment(
    datasets: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    alignments = []
    for left_index, left in enumerate(datasets):
        for right in datasets[left_index + 1:]:
            table_pairs = [
                (left_table, right_table)
                for left_table in left["_tables"]
                for right_table in right["_tables"]
                if (
                    left_table["temporal"]["timestamp_columns"]
                    and right_table["temporal"]["timestamp_columns"]
                )
            ]
            if not table_pairs:
                table_pairs = [
                    (
                        {
                            "source_sheet": None,
                            "source_table": None,
                            "temporal": left["temporal"],
                        },
                        {
                            "source_sheet": None,
                            "source_table": None,
                            "temporal": right["temporal"],
                        },
                    )
                ]
            for left_table, right_table in table_pairs:
                left_temporal = left_table["temporal"]
                right_temporal = right_table["temporal"]
                if (
                    left_temporal["timezone_status"] != "explicit"
                    or right_temporal["timezone_status"] != "explicit"
                ):
                    status = (
                        "timezone_unknown"
                        if (
                            left_temporal["start_utc"]
                            or left_temporal["start_local_or_unknown"]
                        )
                        and (
                            right_temporal["start_utc"]
                            or right_temporal["start_local_or_unknown"]
                        )
                        else "not_available"
                    )
                    overlap_start = overlap_end = None
                elif not left_temporal["start_utc"] or not right_temporal["start_utc"]:
                    status = "not_available"
                    overlap_start = overlap_end = None
                else:
                    overlap_start = max(
                        left_temporal["start_utc"],
                        right_temporal["start_utc"],
                    )
                    overlap_end = min(
                        left_temporal["end_utc"],
                        right_temporal["end_utc"],
                    )
                    status = (
                        "overlapping"
                        if overlap_start <= overlap_end
                        else "no_overlap"
                    )
                    if status == "no_overlap":
                        overlap_start = overlap_end = None
                alignments.append({
                    "dataset_ids": [left["dataset_id"], right["dataset_id"]],
                    "source_sheets": [
                        left_table["source_sheet"],
                        right_table["source_sheet"],
                    ],
                    "source_tables": [
                        left_table["source_table"],
                        right_table["source_table"],
                    ],
                    "timestamp_columns": [
                        left_temporal["timestamp_columns"],
                        right_temporal["timestamp_columns"],
                    ],
                    "timestamped_observation_counts": [
                        left_temporal["valid_timestamp_count"],
                        right_temporal["valid_timestamp_count"],
                    ],
                    "invalid_timestamp_counts": [
                        left_temporal["invalid_timestamp_count"],
                        right_temporal["invalid_timestamp_count"],
                    ],
                    "status": status,
                    "overlap_start_utc": overlap_start,
                    "overlap_end_utc": overlap_end,
                    "left_timezone_status": left_temporal["timezone_status"],
                    "right_timezone_status": right_temporal["timezone_status"],
                    "automatic_time_alignment_performed": False,
                })
    return alignments


def _profile_table(
    dataframe: pd.DataFrame,
    *,
    source_table: int,
    source_sheet: str | None,
) -> dict[str, Any]:
    columns = []
    for column_index, column in enumerate(dataframe.columns):
        series = dataframe.iloc[:, column_index]
        populated = [
            value for value in series.tolist()
            if not _is_missing(value)
        ]
        distinct_count = _distinct_count(series)
        columns.append({
            "source_column": str(column),
            "normalized_name": _normalize_header(column),
            "dtype": str(series.dtype),
            "non_null_count": len(populated),
            "missing_count": len(series) - len(populated),
            "missing_rate": (
                (len(series) - len(populated)) / len(series)
                if len(series)
                else 0.0
            ),
            "distinct_count": distinct_count,
        })

    normalized_headers = [
        _normalize_header(column)
        for column in dataframe.columns
    ]
    normalized_header_text = " ".join(
        header.replace("_", " ")
        for header in normalized_headers
    )
    metric_name_column = _unique_column(dataframe, "metric_name")
    metric_values = (
        " ".join(
            _normalize_header(value).replace("_", " ")
            for value in dataframe[metric_name_column[0]].tolist()
            if not _is_missing(value)
        )
        if metric_name_column
        else ""
    )
    normalized_sheet_name = (
        _normalize_header(source_sheet).replace("_", " ")
        if source_sheet
        else ""
    )
    evidence_text = (
        f"{normalized_sheet_name} {normalized_header_text} {metric_values}"
    )
    if source_sheet and source_sheet.casefold() == "readme":
        domains = ["documentation"]
        data_types = ["documentation"]
    else:
        domains = []
        if _HARDWARE_DOMAIN.search(evidence_text):
            domains.append("hardware")
        if (
            _MANUFACTURING_DOMAIN.search(evidence_text)
            or re.search(r"\bproduction\b", evidence_text)
        ):
            domains.append("manufacturing")
        if re.search(r"\bproduction\b", evidence_text):
            domains.append("production")
        if re.search(
            r"\b(inspection|quality|defect type|defect count|severity)\b",
            evidence_text,
        ):
            domains.append("quality")
        has_cpu_evidence = bool(
            re.search(r"\b(cpu|processor)\b", evidence_text)
            or (
                "cpu benchmark" in normalized_sheet_name
                and {"device_id", "benchmark_id", "benchmark_score"}
                <= set(normalized_headers)
            )
        )
        has_gpu_evidence = bool(
            re.search(r"\b(gpu|graphics)\b", evidence_text)
        )
        has_storage_evidence = bool(
            re.search(r"\b(storage|nvme|ssd|smart)\b", evidence_text)
        )
        has_thermal_evidence = bool(
            re.search(r"\b(thermal|temperature|temp|fan|rpm)\b", evidence_text)
        )
        has_benchmark_evidence = bool(
            _BENCHMARK_COLUMN.search(evidence_text)
            and (
                has_cpu_evidence
                or "benchmark_id" in normalized_headers
            )
        )
        has_event_evidence = bool(
            {"event_id", "event_type"} & set(normalized_headers)
        )
        has_measurement_evidence = bool(
            _MEASUREMENT_COLUMN.search(evidence_text)
        )
        has_temporal_column = any(
            _is_temporal_column(column)
            for column in dataframe.columns
        )
        if has_cpu_evidence:
            domains.append("cpu")
        if has_gpu_evidence:
            domains.append("gpu")
        if has_storage_evidence:
            domains.append("storage")
        if has_thermal_evidence:
            domains.append("thermal")
        if has_event_evidence or (
            has_temporal_column and has_measurement_evidence
        ):
            domains.append("telemetry")
        data_types = []
        if has_benchmark_evidence:
            data_types.append("benchmark")
        if re.search(r"\bproduction\b", evidence_text):
            data_types.append("production")
        if has_event_evidence:
            data_types.append("event")
        has_measurement_column = has_measurement_evidence
        if has_temporal_column:
            data_types.append("snapshot")
            if has_measurement_column:
                data_types.append("time_series")
        elif has_measurement_column:
            data_types.append("telemetry")
        if (
            "hardware" in domains
            and not {"benchmark", "telemetry", "time_series"} & set(data_types)
        ):
            data_types.append("inventory")
        if not data_types:
            data_types.append("static")

    key_columns = _key_columns(dataframe)
    return {
        "source_table": source_table,
        "source_sheet": source_sheet,
        "row_count": int(len(dataframe.index)),
        "column_count": int(len(dataframe.columns)),
        "domains": sorted(set(domains)),
        "data_types": sorted(set(data_types)),
        "columns": columns,
        "candidate_key_columns": [
            {
                "source_column": key["source_column"],
                "distinct_count": key["distinct_count"],
                "duplicate_count": key["duplicate_count"],
                "missing_count": key["missing_count"],
                "unique_ratio": round(key["unique_ratio"], 6),
            }
            for key in key_columns
        ],
        "temporal": _temporal_summary(dataframe),
        "_key_columns": key_columns,
    }


def _source_tables(
    dataframe: pd.DataFrame,
    *,
    is_workbook: bool,
) -> list[dict[str, Any]]:
    if is_workbook and "_source_sheet" in dataframe.columns:
        tables = []
        for source_table, (sheet_name, sheet_frame) in enumerate(
            dataframe.groupby("_source_sheet", sort=False, dropna=False),
            start=1,
        ):
            source_sheet = (
                None
                if _is_missing(sheet_name)
                else str(sheet_name)
            )
            table_frame = sheet_frame.drop(
                columns=["_source_sheet"],
            ).dropna(
                axis=1,
                how="all",
            ).reset_index(drop=True)
            tables.append(_profile_table(
                table_frame,
                source_table=source_table,
                source_sheet=source_sheet,
            ))
        return tables
    return [_profile_table(
        dataframe,
        source_table=1,
        source_sheet=None,
    )]


def profile_multiple_datasets(
    upload_results: list[dict[str, Any]],
) -> dict[str, Any]:
    datasets = []
    for index, item in enumerate(upload_results, start=1):
        dataframe = item.get("dataframe")
        filename = str(item.get("filename") or "File không tên")
        content = item.get("content") or b""
        if not isinstance(dataframe, pd.DataFrame):
            datasets.append({
                "dataset_id": f"DATASET-{index:03d}",
                "filename": filename,
                "status": "unavailable",
                "error": str(item.get("error") or "Dataframe unavailable."),
                "row_count": 0,
                "column_count": 0,
                "columns": [],
                "temporal": _temporal_summary(pd.DataFrame()),
                "tables": [],
                "_tables": [],
                "_key_columns": [],
            })
            continue
        is_workbook = Path(filename).suffix.casefold() == ".xlsx"
        visible_dataframe = (
            dataframe.drop(columns=["_source_sheet"])
            if is_workbook and "_source_sheet" in dataframe.columns
            else dataframe
        )
        tables = _source_tables(dataframe, is_workbook=is_workbook)
        key_columns = _key_columns(visible_dataframe)
        columns = []
        for column_index, column in enumerate(visible_dataframe.columns):
            series = visible_dataframe.iloc[:, column_index]
            populated = [
                value for value in series.tolist()
                if not _is_missing(value)
            ]
            columns.append({
                "source_column": str(column),
                "normalized_name": _normalize_header(column),
                "dtype": str(series.dtype),
                "non_null_count": len(populated),
                "missing_count": len(series) - len(populated),
                "missing_rate": (
                    (len(series) - len(populated)) / len(series)
                    if len(series)
                    else 0.0
                ),
                "distinct_count": _distinct_count(series),
            })
        domains = sorted({
            domain
            for table in tables
            for domain in table["domains"]
            if domain != "documentation"
        })
        data_types = sorted({
            data_type
            for table in tables
            for data_type in table["data_types"]
            if data_type != "documentation"
        })
        if not data_types:
            data_types = ["static"]
        candidate_keys = (
            [
                {
                    "source_table": table["source_table"],
                    "source_sheet": table["source_sheet"],
                    "source_column": key["source_column"],
                    "distinct_count": key["distinct_count"],
                    "duplicate_count": key["duplicate_count"],
                    "missing_count": key["missing_count"],
                    "unique_ratio": round(key["unique_ratio"], 6),
                }
                for table in tables
                for key in table["_key_columns"]
            ]
            if is_workbook
            else [
                {
                    "source_column": key["source_column"],
                    "distinct_count": key["distinct_count"],
                    "duplicate_count": key["duplicate_count"],
                    "missing_count": key["missing_count"],
                    "unique_ratio": round(key["unique_ratio"], 6),
                }
                for key in key_columns
            ]
        )
        datasets.append({
            "dataset_id": f"DATASET-{index:03d}",
            "filename": filename,
            "status": "profiled",
            "source_sha256": hashlib.sha256(content).hexdigest(),
            "row_count": int(len(dataframe.index)),
            "column_count": int(len(visible_dataframe.columns)),
            "domains": domains,
            "data_types": data_types,
            "columns": columns,
            "candidate_key_columns": candidate_keys,
            "temporal": _temporal_summary(visible_dataframe),
            "tables": [
                {
                    key: value
                    for key, value in table.items()
                    if not key.startswith("_")
                }
                for table in tables
            ],
            "_tables": tables,
            "_key_columns": key_columns,
        })
    relationships = _dataset_relationships(datasets)
    temporal_alignments = _temporal_alignment(datasets)
    public_datasets = [
        {key: value for key, value in dataset.items() if not key.startswith("_")}
        for dataset in datasets
    ]
    return {
        "profiling_version": "1.0.0",
        "dataset_count": len(public_datasets),
        "datasets": public_datasets,
        "relationships": relationships,
        "temporal_alignments": temporal_alignments,
        "lineage": [
            {
                "dataset_id": dataset["dataset_id"],
                "source_filename": dataset["filename"],
                "source_sha256": dataset.get("source_sha256"),
                "source_row_count": dataset["row_count"],
                "source_columns": [
                    column["source_column"]
                    for column in dataset["columns"]
                ],
            }
            for dataset in public_datasets
        ],
        "join_policy": {
            "automatic_join_performed": False,
            "row_append_merge_performed": False,
            "reason": (
                "Relationships are reported as evidence only; schemas, "
                "keys, unmatched records, and time alignment require review."
            ),
        },
    }
