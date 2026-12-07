from __future__ import annotations

import pandas as pd
import pytest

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


def test_profiles_event_keys_and_temporal_relationships_per_workbook_sheet() -> None:
    profile = profile_multiple_datasets([
        {
            "filename": "inventory.xlsx",
            "content": b"workbook",
            "dataframe": pd.DataFrame({
                "_source_sheet": [
                    "Hardware_Inventory",
                    "Hardware_Inventory",
                    "GPU_Telemetry",
                    "GPU_Telemetry",
                    "GPU_Telemetry",
                ],
                "device_id": ["HW-1", "HW-2", "HW-1", "HW-1", "HW-2"],
                "inventory_date": [
                    "2026-12-01",
                    "2026-12-02",
                    None,
                    None,
                    None,
                ],
                "timestamp": [
                    None,
                    None,
                    "2026-12-04T10:00:00Z",
                    "2026-12-04T10:05:00Z",
                    "2026-12-04T10:10:00Z",
                ],
                "gpu_temperature_C": [None, None, 68, 70, 72],
            }),
        },
        {
            "filename": "events.csv",
            "content": b"events",
            "dataframe": pd.DataFrame({
                "event_id": ["EVT-001", "EVT-002", "EVT-002", "EVT-004"],
                "device_id": ["HW-1", "HW-1", "HW-2", None],
                "event_timestamp": [
                    "2026-12-04T10:01:00Z",
                    "2026-12-04T10:03:00Z",
                    "NOT_A_TIMESTAMP",
                    "2026-12-04T10:04:00Z",
                ],
                "metric_name": [
                    "gpu_temperature",
                    "fan_speed_rpm",
                    "gpu_temperature",
                    "fan_speed_rpm",
                ],
                "metric_value": [68, 1800, 72, 1700],
                "metric_unit": ["Cel", "rpm", "Cel", "rpm"],
            }),
        },
    ])

    inventory = next(
        table
        for table in profile["datasets"][0]["tables"]
        if table["source_sheet"] == "Hardware_Inventory"
    )
    gpu_telemetry = next(
        table
        for table in profile["datasets"][0]["tables"]
        if table["source_sheet"] == "GPU_Telemetry"
    )
    assert inventory["temporal"]["timestamp_columns"] == []
    assert gpu_telemetry["temporal"]["timestamp_columns"] == ["timestamp"]
    workbook_device_keys = [
        item
        for item in profile["datasets"][0]["candidate_key_columns"]
        if item["source_column"] == "device_id"
    ]
    assert {
        item["source_sheet"]: item["distinct_count"]
        for item in workbook_device_keys
    } == {
        "Hardware_Inventory": 2,
        "GPU_Telemetry": 2,
    }
    assert profile["datasets"][1]["temporal"]["timestamp_columns"] == [
        "event_timestamp"
    ]
    assert profile["datasets"][1]["temporal"]["valid_timestamp_count"] == 3
    assert profile["datasets"][1]["temporal"]["invalid_timestamp_count"] == 1

    event_id = next(
        column
        for column in profile["datasets"][1]["candidate_key_columns"]
        if column["source_column"] == "event_id"
    )
    assert event_id["distinct_count"] == 3
    assert event_id["duplicate_count"] == 1
    assert event_id["unique_ratio"] == 0.75

    inventory_relationship = next(
        relationship
        for relationship in profile["relationships"]
        if relationship["source_sheet"] == "Hardware_Inventory"
    )
    assert inventory_relationship["cardinality"] == "one_to_many"
    assert inventory_relationship["status"] == "partial_match"
    assert inventory_relationship["matched_distinct_values"] == 2
    assert inventory_relationship["target_missing_key_count"] == 1
    assert inventory_relationship["automatic_join_performed"] is False

    gpu_alignment = next(
        alignment
        for alignment in profile["temporal_alignments"]
        if alignment["source_sheets"][0] == "GPU_Telemetry"
    )
    assert gpu_alignment["status"] == "overlapping"
    assert gpu_alignment["overlap_start_utc"] == "2026-12-04T10:01:00+00:00"
    assert gpu_alignment["overlap_end_utc"] == "2026-12-04T10:04:00+00:00"
    assert gpu_alignment["invalid_timestamp_counts"] == [0, 1]
    assert profile["join_policy"]["automatic_join_performed"] is False
    assert profile["join_policy"]["row_append_merge_performed"] is False


@pytest.mark.parametrize(
    ("left_keys", "right_keys", "expected_cardinality", "expected_status"),
    [
        (["D-1", "D-2"], ["D-1", "D-2"], "one_to_one", "validated"),
        (["D-1", "D-2"], ["D-1", "D-1", "D-2"], "one_to_many", "validated"),
        (["D-1", "D-1"], ["D-1", "D-1"], "many_to_many", "validated"),
        (["D-1", "D-2"], ["D-1", "D-3"], "one_to_one", "partial_match"),
    ],
)
def test_relationship_cardinality_and_match_coverage_cases(
    left_keys: list[str],
    right_keys: list[str],
    expected_cardinality: str,
    expected_status: str,
) -> None:
    profile = profile_multiple_datasets([
        {
            "filename": "inventory.csv",
            "content": b"inventory",
            "dataframe": pd.DataFrame({"device_id": left_keys}),
        },
        {
            "filename": "events.csv",
            "content": b"events",
            "dataframe": pd.DataFrame({"device_id": right_keys}),
        },
    ])

    relationship = profile["relationships"][0]
    assert relationship["cardinality"] == expected_cardinality
    assert relationship["status"] == expected_status
    assert relationship["automatic_join_performed"] is False
    assert relationship["unmatched_reference_values"] == (
        1 if expected_status == "partial_match" else 0
    )


def test_blank_keys_are_missing_and_invalid_or_mixed_timestamps_stay_explicit() -> None:
    profile = profile_multiple_datasets([
        {
            "filename": "inventory.csv",
            "content": b"inventory",
            "dataframe": pd.DataFrame({
                "device_id": ["D-1", "D-2"],
                "inventory_date": ["2026-12-01", "2026-12-02"],
            }),
        },
        {
            "filename": "events.csv",
            "content": b"events",
            "dataframe": pd.DataFrame({
                "device_id": ["D-1", "  ", "D-3"],
                "event_timestamp": [
                    "2026-12-04T10:00:00Z",
                    "2026-12-04T11:00:00+01:00",
                    "NOT_A_TIMESTAMP",
                ],
            }),
        },
    ])

    inventory = profile["datasets"][0]
    events = profile["datasets"][1]
    assert inventory["temporal"]["timestamp_columns"] == []
    assert inventory["temporal"]["valid_timestamp_count"] == 0
    assert events["temporal"]["timezone_status"] == "explicit"
    assert events["temporal"]["valid_timestamp_count"] == 2
    assert events["temporal"]["invalid_timestamp_count"] == 1
    relationship = profile["relationships"][0]
    assert relationship["cardinality"] == "one_to_one"
    assert relationship["status"] == "partial_match"
    assert relationship["target_missing_key_count"] == 1
    assert relationship["unmatched_reference_samples"] == ["D-3"]
    assert profile["temporal_alignments"][0]["status"] == "not_available"


def test_all_invalid_and_timezone_naive_timestamps_are_not_aligned() -> None:
    profile = profile_multiple_datasets([
        {
            "filename": "invalid.csv",
            "content": b"invalid",
            "dataframe": pd.DataFrame({
                "event_timestamp": ["bad-1", "bad-2"],
            }),
        },
        {
            "filename": "naive.csv",
            "content": b"naive",
            "dataframe": pd.DataFrame({
                "observed_at": ["2026-12-04T10:00:00"],
            }),
        },
    ])

    invalid_temporal = profile["datasets"][0]["temporal"]
    naive_temporal = profile["datasets"][1]["temporal"]
    assert invalid_temporal["timestamp_columns"] == ["event_timestamp"]
    assert invalid_temporal["valid_timestamp_count"] == 0
    assert invalid_temporal["invalid_timestamp_count"] == 2
    assert invalid_temporal["timezone_status"] == "not_available"
    assert naive_temporal["timezone_status"] == "missing"
    assert naive_temporal["start_utc"] is None
    assert profile["temporal_alignments"][0]["status"] == "not_available"


def test_profiles_workbook_domains_without_promoting_production_defects_to_quality() -> None:
    profile = profile_multiple_datasets([
        {
            "filename": "multi_domain.xlsx",
            "content": b"workbook",
            "dataframe": pd.DataFrame({
                "_source_sheet": [
                    "CPU_Benchmark",
                    "GPU_Telemetry",
                    "Storage_Health",
                    "Production_Daily",
                    "Quality_Inspection",
                ],
                "device_id": ["D-1", "D-1", "D-1", None, None],
                "benchmark_id": ["B-1", None, None, None, None],
                "benchmark_score": [100, None, None, None, None],
                "timestamp": [
                    None,
                    "2026-12-04T10:00:00Z",
                    None,
                    None,
                    None,
                ],
                "gpu_temperature_C": [None, 68, None, None, None],
                "storage_model": [None, None, "SSD", None, None],
                "actual_units": [None, None, None, 100, None],
                "defect_units": [None, None, None, 3, None],
                "inspection_id": [None, None, None, None, "QI-1"],
                "defect_type": [None, None, None, None, "Surface"],
            }),
        },
    ])

    sheets = {
        table["source_sheet"]: table
        for table in profile["datasets"][0]["tables"]
    }
    assert "cpu" in sheets["CPU_Benchmark"]["domains"]
    assert "benchmark" in sheets["CPU_Benchmark"]["data_types"]
    assert {"gpu", "thermal", "telemetry"} <= set(
        sheets["GPU_Telemetry"]["domains"]
    )
    assert "storage" in sheets["Storage_Health"]["domains"]
    assert {"manufacturing", "production"} <= set(
        sheets["Production_Daily"]["domains"]
    )
    assert "quality" not in sheets["Production_Daily"]["domains"]
    assert "quality" in sheets["Quality_Inspection"]["domains"]
