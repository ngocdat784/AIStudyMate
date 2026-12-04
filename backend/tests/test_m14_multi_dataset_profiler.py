from __future__ import annotations

import pandas as pd

from app.services.multi_dataset_profiler import profile_multiple_datasets


def test_profiles_cross_file_keys_without_automatically_joining() -> None:
    profile = profile_multiple_datasets([
        {
            "filename": "devices.csv",
            "content": b"device master",
            "dataframe": pd.DataFrame({
                "Device ID": ["HW-1", "HW-2"],
                "Model": ["A", "B"],
            }),
        },
        {
            "filename": "telemetry.csv",
            "content": b"device readings",
            "dataframe": pd.DataFrame({
                "device_id": ["HW-1", "HW-1", "HW-2"],
                "Observed At": [
                    "2026-12-04T09:30:00+07:00",
                    "2026-12-04T09:31:00+07:00",
                    "2026-12-04T09:32:00+07:00",
                ],
                "Temperature": [72, 73, 68],
            }),
        },
    ])

    relationship = profile["relationships"][0]
    assert relationship["status"] == "validated"
    assert relationship["cardinality"] == "one_to_many"
    assert relationship["match_rate"] == 1
    assert relationship["automatic_join_performed"] is False
    assert profile["join_policy"]["automatic_join_performed"] is False
    assert profile["temporal_alignments"][0]["status"] == "not_available"
    assert len(profile["lineage"]) == 2
    assert "_key_columns" not in profile["datasets"][0]


def test_reports_unmatched_foreign_keys_and_time_overlap() -> None:
    profile = profile_multiple_datasets([
        {
            "filename": "devices.csv",
            "content": b"device master",
            "dataframe": pd.DataFrame({
                "Device ID": ["HW-1", "HW-2"],
                "Observed At": ["2026-12-04T09:00:00Z", "2026-12-04T10:00:00Z"],
            }),
        },
        {
            "filename": "events.csv",
            "content": b"device events",
            "dataframe": pd.DataFrame({
                "device_id": ["HW-1", "HW-3"],
                "Observed At": ["2026-12-04T09:30:00Z", "2026-12-04T11:00:00Z"],
            }),
        },
    ])

    relationship = profile["relationships"][0]
    assert relationship["status"] == "partial_match"
    assert relationship["unmatched_reference_values"] == 1
    assert relationship["unmatched_reference_samples"] == ["HW-3"]
    assert profile["temporal_alignments"][0]["status"] == "overlapping"


def test_does_not_assume_timezone_and_measures_ingest_lag_when_explicit() -> None:
    profile = profile_multiple_datasets([
        {
            "filename": "observations.csv",
            "content": b"observations",
            "dataframe": pd.DataFrame({
                "Observed At": ["2026-12-04T09:30:00"],
                "Ingested At": ["2026-12-04T09:30:05"],
            }),
        },
        {
            "filename": "events.csv",
            "content": b"events",
            "dataframe": pd.DataFrame({
                "Observed At": ["2026-12-04T09:30:00Z"],
            }),
        },
    ])
    naive_temporal = profile["datasets"][0]["temporal"]
    assert naive_temporal["timezone_status"] == "missing"
    assert naive_temporal["start_utc"] is None
    assert naive_temporal["ingest_lag"]["status"] == "timezone_unknown"
    assert profile["temporal_alignments"][0]["status"] == "timezone_unknown"

    explicit = profile_multiple_datasets([
        {
            "filename": "observations.csv",
            "content": b"observations",
            "dataframe": pd.DataFrame({
                "Observed At": ["2026-12-04T09:30:00Z"],
                "Ingested At": ["2026-12-04T09:30:05Z"],
            }),
        },
        {
            "filename": "events.csv",
            "content": b"events",
            "dataframe": pd.DataFrame({
                "Observed At": ["2026-12-04T09:31:00Z"],
            }),
        },
    ])
    lag = explicit["datasets"][0]["temporal"]["ingest_lag"]
    assert lag["status"] == "measured"
    assert lag["median_seconds"] == 5
