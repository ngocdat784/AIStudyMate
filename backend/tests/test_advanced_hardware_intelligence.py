import pandas as pd

from app.services.advanced_hardware_intelligence import (
    analyze_advanced_hardware_intelligence,
)
from app.services.cross_domain_hardware_intelligence import (
    analyze_cross_domain_hardware,
)
from app.services.hardware_knowledge_base import profile_hardware_dataframe
from app.services.hardware_service import analyze_hardware_dataframe
from app.services.specialized_hardware_analyzers import (
    analyze_specialized_hardware,
)


def _analyze(frame: pd.DataFrame, source_id: str = "telemetry.csv") -> dict:
    frame.attrs["source_filename"] = source_id
    profile = profile_hardware_dataframe(frame)
    specialized = analyze_specialized_hardware(
        frame,
        hardware_profile=profile,
    )
    cross_domain = analyze_cross_domain_hardware([{
        "source_id": source_id,
        "dataframe": frame,
        "hardware_profile": profile,
        "specialized_hardware_analysis": specialized,
    }])
    analysis = {
        "hardware_profile": profile,
        "specialized_hardware_analysis": specialized,
        "cross_domain_hardware_intelligence": cross_domain,
    }
    return analyze_advanced_hardware_intelligence(
        analysis,
        sources=[{"source_id": source_id, "dataframe": frame}],
    )


def test_benchmark_comparison_requires_matching_workload_and_version():
    result = _analyze(pd.DataFrame({
        "Benchmark": ["CrystalDiskMark"] * 3,
        "Workload": ["SEQ1M Q8T1", "SEQ1M Q8T1", "RND4K Q1T1"],
        "Benchmark Version": ["8.0"] * 3,
        "Test Conditions": ["1GiB, 5 runs"] * 3,
        "Device": ["SSD-A", "SSD-B", "SSD-C"],
        "Benchmark Score": [5000, 4800, 90],
    }))

    comparisons = result["benchmark_intelligence"]["comparisons"]
    assert len(comparisons) == 1
    assert comparisons[0]["comparability"] == "matched_declared_conditions"
    assert {
        item["device"] for item in comparisons[0]["devices"]
    } == {"SSD-A", "SSD-B"}
    assert (
        result["multi_device_comparison"]["status"]
        == "available"
    )


def test_performance_regression_requires_timestamps_and_same_metric_series():
    frame = pd.DataFrame({
        "Timestamp": pd.date_range(
            "2026-11-25",
            periods=6,
            freq="D",
            tz="UTC",
        ),
        "Device": ["SSD-A"] * 6,
        "Storage Write Throughput (MB/s)": [
            1000, 1010, 990, 800, 790, 810,
        ],
    })
    result = _analyze(frame)

    finding = result["performance_regression"]["findings"][0]
    assert finding["metric"] == "storage.write_throughput"
    assert finding["status"] == "regression_candidate"
    assert finding["adverse_change_percent"] == 20.0
    assert result["predictive_monitoring"]["status"] == "available"
    assert result["predictive_monitoring"]["forecasts"][0][
        "forecast_is_failure_probability"
    ] is False
    assert finding["source_references"]


def test_long_format_timestamped_metrics_are_analyzed_without_inventing_time():
    frame = pd.DataFrame({
        "Timestamp": pd.date_range(
            "2026-11-25",
            periods=6,
            freq="D",
            tz="UTC",
        ),
        "Device": ["SSD-A"] * 6,
        "Sensor": ["Write Throughput"] * 6,
        "Value": [1000, 1010, 990, 800, 790, 810],
        "Unit": ["MB/s"] * 6,
    })
    result = _analyze(frame)

    assert len(result["performance_regression"]["findings"]) == 1
    finding = result["performance_regression"]["findings"][0]
    assert finding["unit"] == "MB/s"
    assert all(
        reference["source_column"] == "Value"
        for reference in finding["source_references"]
    )


def test_snapshot_does_not_create_regression_or_predictive_failure_claim():
    result = _analyze(pd.DataFrame({
        "Device": ["SSD-A"],
        "Storage Write Throughput (MB/s)": [500],
    }))

    assert result["performance_regression"]["status"] == "insufficient_data"
    assert result["performance_regression"]["findings"] == []
    assert result["predictive_monitoring"]["status"] == "insufficient_data"


def test_health_score_uses_only_explicit_health_indicators():
    result = _analyze(pd.DataFrame({
        "Device": ["SSD-A", "SSD-A"],
        "SSD Life Remaining (%)": [80, 60],
        "Available Spare (%)": [90, 90],
    }))

    health = result["hardware_health_score"]
    assert health["status"] == "available"
    scores = {
        item["indicator"]: item["score"]
        for item in health["devices"]
    }
    assert scores == {
        "available spare": 90.0,
        "ssd life remaining": 70.0,
    }
    assert all(
        item["score_type"] == "reported_indicator_median"
        for item in health["devices"]
    )
    no_indicators = _analyze(pd.DataFrame({
        "Device": ["SSD-A"],
        "Temperature (deg C)": [60],
    }))
    assert (
        no_indicators["hardware_health_score"]["status"]
        == "insufficient_data"
    )


def test_continuous_learning_rejects_unvalidated_and_unlinked_feedback():
    frame = pd.DataFrame({
        "Device": ["SSD-A"],
        "Storage Write Throughput (MB/s)": [500],
    })
    frame.attrs["source_filename"] = "telemetry.csv"
    profile = profile_hardware_dataframe(frame)
    cross_domain = analyze_cross_domain_hardware([{
        "source_id": "telemetry.csv",
        "dataframe": frame,
        "hardware_profile": profile,
        "specialized_hardware_analysis": analyze_specialized_hardware(
            frame,
            hardware_profile=profile,
        ),
    }])
    evidence_id = cross_domain["evidence"][0]["evidence_id"]
    result = analyze_advanced_hardware_intelligence(
        {"cross_domain_hardware_intelligence": cross_domain},
        sources=[{"source_id": "telemetry.csv", "dataframe": frame}],
        validated_feedback=[
            {
                "validation_status": "validated",
                "label": "confirmed_issue",
                "reviewer_id": "operator-1",
                "evidence_ids": [evidence_id],
            },
            {
                "validation_status": "pending",
                "label": "useful",
                "reviewer_id": "operator-2",
                "evidence_ids": [evidence_id],
            },
            {
                "validation_status": "validated",
                "label": "useful",
                "reviewer_id": "operator-3",
                "evidence_ids": ["unknown-evidence"],
            },
        ],
    )

    learning = result["continuous_learning"]
    assert learning["validated_sample_count"] == 1
    assert learning["rejected_unvalidated_sample_count"] == 2
    assert learning["model_update_performed"] is False
    assert learning["status"] == "awaiting_validated_feedback"


def test_hardware_analysis_response_includes_advanced_intelligence():
    result = analyze_hardware_dataframe(pd.DataFrame({
        "Device": ["NVIDIA RTX 4070"],
        "GPU Temperature (deg C)": [72],
    }))

    intelligence = result["advanced_hardware_intelligence"]
    assert intelligence["schema_version"] == "1.0.0"
    assert intelligence["automated_diagnostics"]["status"] in {
        "available",
        "insufficient_data",
    }
    assert "continuous_learning" in intelligence
