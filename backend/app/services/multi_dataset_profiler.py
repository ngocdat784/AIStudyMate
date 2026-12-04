from __future__ import annotations

import hashlib
import re
import unicodedata
from typing import Any

import pandas as pd


_KEY_COLUMN = re.compile(
    r"(?:^|_)(?:id|key|code|serial|uuid|asset_tag|device_id|host_id|"
    r"component_id|product_id|batch_id)(?:$|_)",
)
_TIME_COLUMN = re.compile(
    r"\b(date|time|timestamp|observed_at|ingested_at|collected_at)\b",
    re.IGNORECASE,
)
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
            "unique_ratio": (
                distinct_count / len(values)
                if values
                else 0.0
            ),
        })
    return columns


def _distinct_count(series: pd.Series) -> int:
    try:
        return int(series.nunique(dropna=True))
    except TypeError:
        return len({
            repr(value)
            for value in series.tolist()
            if not _is_missing(value)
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
    normalized_names = [
        _normalize_header(column)
        for column in dataframe.columns
    ]
    candidates = [
        (index, str(column))
        for index, column in enumerate(dataframe.columns)
        if _TIME_COLUMN.search(normalized_names[index])
        and normalized_names.count(normalized_names[index]) == 1
    ]
    parsed: dict[str, pd.Series] = {}
    timezone_status = "not_available"
    raw_timestamp_values: list[str] = []
    for column_index, column in candidates:
        try:
            values = pd.to_datetime(
                dataframe.iloc[:, column_index],
                errors="coerce",
                utc=True,
            )
        except (TypeError, ValueError, OverflowError):
            continue
        valid = values.dropna()
        if valid.empty:
            continue
        parsed[column] = valid
        raw_values = [
            str(value).strip()
            for value in dataframe.iloc[:, column_index].tolist()
            if not _is_missing(value) and str(value).strip()
        ]
        timezone_status = _timezone_status(raw_values)
        raw_timestamp_values = raw_values
        break
    if not parsed:
        return {
            "timestamp_columns": [],
            "timezone_status": "not_available",
            "start_utc": None,
            "end_utc": None,
            "start_local_or_unknown": None,
            "end_local_or_unknown": None,
            "median_sampling_interval_seconds": None,
            "ingest_lag": {
                "status": "not_available",
                "median_seconds": None,
                "negative_lag_count": None,
            },
        }
    column, values = next(iter(parsed.items()))
    ordered = values.sort_values().drop_duplicates()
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
                    errors="coerce",
                    utc=True,
                )
                ingested = pd.to_datetime(
                    dataframe.iloc[:, ingested_column[1]],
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
    has_explicit_timezone = timezone_status == "explicit"
    return {
        "timestamp_columns": list(parsed),
        "primary_timestamp_column": column,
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
            else min(raw_timestamp_values)
            if raw_timestamp_values
            else None
        ),
        "end_local_or_unknown": (
            None
            if has_explicit_timezone
            else max(raw_timestamp_values)
            if raw_timestamp_values
            else None
        ),
        "median_sampling_interval_seconds": (
            float(intervals.median()) if not intervals.empty else None
        ),
        "ingest_lag": ingest_lag_summary,
    }


def _dataset_relationships(
    datasets: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    relationships = []
    for left_index, left in enumerate(datasets):
        for right in datasets[left_index + 1:]:
            for left_key in left["_key_columns"]:
                for right_key in right["_key_columns"]:
                    if left_key["normalized_name"] != right_key["normalized_name"]:
                        continue
                    left_values = left_key["values"]
                    right_values = right_key["values"]
                    left_set = set(left_values)
                    right_set = set(right_values)
                    overlap = left_set & right_set
                    left_unique = bool(left_values) and (
                        len(left_set) == len(left_values)
                    )
                    right_unique = bool(right_values) and (
                        len(right_set) == len(right_values)
                    )
                    if left_unique and right_unique:
                        parent, reference = left, right
                        parent_values, reference_values = left_set, right_values
                        cardinality = "one_to_one"
                    elif left_unique:
                        parent, reference = left, right
                        parent_values, reference_values = left_set, right_values
                        cardinality = "one_to_many"
                    elif right_unique:
                        parent, reference = right, left
                        parent_values, reference_values = right_set, left_values
                        cardinality = "one_to_many"
                    else:
                        parent, reference = left, right
                        parent_values, reference_values = left_set, right_values
                        cardinality = "unknown"
                    unmatched = [
                        value
                        for value in reference_values
                        if value not in parent_values
                    ]
                    match_rate = (
                        (len(reference_values) - len(unmatched))
                        / len(reference_values)
                        if reference_values
                        else 0.0
                    )
                    status = (
                        "validated"
                        if cardinality != "unknown"
                        and bool(overlap)
                        and not unmatched
                        else "partial_match"
                        if bool(overlap)
                        else "unmatched"
                    )
                    relationships.append({
                        "source_dataset_id": parent["dataset_id"],
                        "source_column": (
                            left_key["source_column"]
                            if parent is left
                            else right_key["source_column"]
                        ),
                        "target_dataset_id": reference["dataset_id"],
                        "target_column": (
                            right_key["source_column"]
                            if reference is right
                            else left_key["source_column"]
                        ),
                        "relationship_type": "shared_key",
                        "status": status,
                        "cardinality": cardinality,
                        "matched_distinct_values": len(overlap),
                        "unmatched_reference_values": len(unmatched),
                        "unmatched_reference_samples": unmatched[:10],
                        "match_rate": round(match_rate, 6),
                        "automatic_join_performed": False,
                        "evidence": [
                            "matching normalized identifier column names",
                            "observed key-value overlap measured",
                            "key cardinality and unmatched values measured",
                        ],
                    })
    return relationships


def _temporal_alignment(
    datasets: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    alignments = []
    for left_index, left in enumerate(datasets):
        for right in datasets[left_index + 1:]:
            left_temporal = left["temporal"]
            right_temporal = right["temporal"]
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
            alignments.append({
                "dataset_ids": [left["dataset_id"], right["dataset_id"]],
                "status": status,
                "overlap_start_utc": overlap_start,
                "overlap_end_utc": overlap_end,
                "left_timezone_status": left_temporal["timezone_status"],
                "right_timezone_status": right_temporal["timezone_status"],
                "automatic_time_alignment_performed": False,
            })
    return alignments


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
                "_key_columns": [],
            })
            continue
        columns = []
        key_columns = _key_columns(dataframe)
        for column_index, column in enumerate(dataframe.columns):
            series = dataframe.iloc[:, column_index]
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
        header_text = " ".join(str(column) for column in dataframe.columns)
        domains = []
        if _HARDWARE_DOMAIN.search(header_text):
            domains.append("hardware")
        if _MANUFACTURING_DOMAIN.search(header_text):
            domains.append("manufacturing")
        data_types = []
        if _BENCHMARK_COLUMN.search(header_text):
            data_types.append("benchmark")
        if _MANUFACTURING_DOMAIN.search(header_text):
            data_types.append("production")
        if _TIME_COLUMN.search(
            " ".join(_normalize_header(column) for column in dataframe.columns)
        ):
            data_types.append("snapshot")
            if _MEASUREMENT_COLUMN.search(header_text):
                data_types.append("time_series")
        elif _MEASUREMENT_COLUMN.search(header_text):
            data_types.append("telemetry")
        if _HARDWARE_DOMAIN.search(header_text) and "benchmark" not in data_types:
            data_types.append("inventory")
        if not data_types:
            data_types.append("static")
        datasets.append({
            "dataset_id": f"DATASET-{index:03d}",
            "filename": filename,
            "status": "profiled",
            "source_sha256": hashlib.sha256(content).hexdigest(),
            "row_count": int(len(dataframe.index)),
            "column_count": int(len(dataframe.columns)),
            "domains": sorted(domains),
            "data_types": sorted(set(data_types)),
            "columns": columns,
            "candidate_key_columns": [
                {
                    "source_column": key["source_column"],
                    "distinct_count": key["distinct_count"],
                    "unique_ratio": round(key["unique_ratio"], 6),
                }
                for key in key_columns
            ],
            "temporal": _temporal_summary(dataframe),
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
