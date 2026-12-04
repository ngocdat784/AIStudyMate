from datetime import datetime, timedelta, timezone

from app.services.hardware_temporal_intelligence import (
    analyze_hardware_telemetry,
)


def _record(
    index: int,
    *,
    observed_at: datetime,
    ingested_at: datetime,
    value: float | None,
    unit: str = "Cel",
    quality_status: str = "valid",
) -> dict:
    return {
        "id": index,
        "device_id": "HW-001",
        "metric": "cpu_temperature",
        "value": value,
        "unit": unit,
        "normalized_value": value,
        "normalized_unit": unit,
        "conversion_metadata": {"unit_compatibility": "compatible"},
        "observed_at": observed_at,
        "ingested_at": ingested_at,
        "quality_status": quality_status,
    }


def test_temporal_analysis_tracks_duplicates_order_lateness_and_missing_slots():
    start = datetime(2026, 12, 4, 10, tzinfo=timezone.utc)
    ingest = start + timedelta(minutes=10)
    records = [
        _record(1, observed_at=start, ingested_at=ingest, value=70),
        _record(
            2,
            observed_at=start,
            ingested_at=ingest + timedelta(seconds=1),
            value=70,
        ),
        _record(
            3,
            observed_at=start + timedelta(minutes=2),
            ingested_at=ingest + timedelta(seconds=2),
            value=80,
        ),
        _record(
            4,
            observed_at=start + timedelta(minutes=1),
            ingested_at=ingest + timedelta(seconds=3),
            value=75,
        ),
    ]

    result = analyze_hardware_telemetry(
        records,
        timezone_name="Asia/Ho_Chi_Minh",
        sampling_interval_seconds=60,
        allowed_lateness_seconds=300,
    )

    assert result["status"] == "available"
    assert result["duplicate_record_count"] == 1
    assert result["conflicting_duplicate_group_count"] == 0
    assert result["out_of_order_record_count"] == 1
    assert result["late_arrival_count"] == 4
    assert result["missing_interval_count"] == 0
    assert result["series"][0]["point_count"] == 3
    assert result["timezone"] == "Asia/Ho_Chi_Minh"
    assert result["causality_policy"].endswith("do not establish causation.")


def test_conflicting_duplicates_are_excluded_and_missing_values_are_not_zero():
    start = datetime(2026, 12, 4, 10, tzinfo=timezone.utc)
    records = [
        _record(1, observed_at=start, ingested_at=start, value=70),
        _record(
            2,
            observed_at=start,
            ingested_at=start + timedelta(seconds=1),
            value=90,
        ),
        _record(
            3,
            observed_at=start + timedelta(minutes=1),
            ingested_at=start + timedelta(minutes=1),
            value=None,
            quality_status="not_measured",
        ),
    ]
    records[2]["conversion_metadata"]["unit_compatibility"] = "unknown"

    result = analyze_hardware_telemetry(
        records,
        timezone_name="UTC",
        sampling_interval_seconds=60,
    )

    assert result["conflicting_duplicate_group_count"] == 1
    assert result["quality_status_counts"]["not_measured"] == 1
    assert result["status"] == "insufficient_data"
    assert result["series"] == []
