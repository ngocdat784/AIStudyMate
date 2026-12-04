from __future__ import annotations

import re
from typing import Any


_TEMPORAL_NAME = re.compile(
    r"\b(date|time|timestamp|observed_at|ingested_at|collected_at)\b",
    re.IGNORECASE,
)
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}(?:[Tt ].*)?$")
_TIMEZONE_SUFFIX = re.compile(r"(?:[Zz]|[+-]\d{2}:?\d{2})$")


def detect_temporal(
    tables: list[dict[str, Any]],
    records: list[dict[str, Any]],
) -> dict[str, Any]:
    timestamp_columns: list[str] = []
    timestamp_samples: list[str] = []
    for table in tables:
        for column in table.get("columns", []):
            name = str(column.get("name", ""))
            if column.get("inferred_type") == "datetime" or _TEMPORAL_NAME.search(name):
                samples = [
                    str(row.get(name, "")).strip()
                    for row in records
                    if row.get(name) not in (None, "")
                ]
                iso_samples = [value for value in samples if _ISO_DATE.match(value)]
                if samples and len(iso_samples) / len(samples) < 0.8:
                    continue
                if samples or column.get("inferred_type") == "datetime":
                    timestamp_columns.append(name)
                    timestamp_samples.extend(iso_samples)
    timestamp_columns = list(dict.fromkeys(timestamp_columns))
    timezone_sample_count = sum(
        bool(_TIMEZONE_SUFFIX.search(value))
        for value in timestamp_samples
    )
    timezone_status = (
        "not_present"
        if not timestamp_columns
        else "explicit"
        if timezone_sample_count == len(timestamp_samples)
        else "mixed"
        if timezone_sample_count
        else "missing"
    )
    return {
        "has_timestamp": bool(timestamp_columns),
        "timestamp_columns": timestamp_columns,
        "timezone_status": timezone_status,
    }
