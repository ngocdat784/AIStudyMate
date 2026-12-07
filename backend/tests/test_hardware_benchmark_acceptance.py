import json
from pathlib import Path

from app.routes.hardware import _parse_hardware_content
from app.services.hardware_qa_evaluator import (
    build_hardware_qa_report,
    evaluate_hardware_qa_case,
    failed_hardware_qa_case,
)
from app.services.hardware_service import analyze_hardware_dataframe


BACKEND_ROOT = Path(__file__).resolve().parents[1]
BENCHMARK_PATH = BACKEND_ROOT / "test_data" / "hardware_intelligence_benchmark.json"


def _benchmark_case():
    suite = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    case = suite["cases"][0]
    fixture_path = BACKEND_ROOT / "test_data" / case["fixture"]
    dataframe = _parse_hardware_content(
        fixture_path.name,
        fixture_path.read_bytes(),
    )
    return suite, case, dataframe, analyze_hardware_dataframe(dataframe)


def test_hardware_benchmark_tracks_proposed_targets_without_certifying_them():
    suite, case, dataframe, result = _benchmark_case()
    expected = case["expected"]

    assert suite["evaluation_status"] == "baseline_regression_only"
    assert suite["target_status"] == "not_certified"
    assert suite["targets_are_proposed_goals"] is True
    assert len(suite["cases"]) >= 1
    assert len(suite["coverage_matrix"]) == 12
    assert len(suite["coverage_gaps"]) >= 10
    assert len(dataframe) == expected["row_count"]
    assert len(dataframe.columns) == expected["column_count"]
    assert result["dataset_classification"]["domain"] == expected["domain"]


def test_hardware_benchmark_golden_case_covers_topics_mappings_units_and_evidence():
    _, case, _, result = _benchmark_case()
    expected = case["expected"]
    profile = result["hardware_profile"]
    telemetry = result["telemetry"]

    assert set(profile["hardware_categories"]) == set(
        expected["hardware_categories"]
    )
    assert len(telemetry["records"]) == expected["row_count"]
    assert telemetry["record_validation"]["status"] == "valid"
    assert telemetry["record_validation"]["valid_record_count"] == 6
    assert telemetry["metadata"]["resource_attributes"]["host.name"] == (
        expected["metadata"]["host"]
    )
    assert telemetry["metadata"]["collection_timestamp_raw"] == (
        expected["metadata"]["collection_timestamp_raw"]
    )
    assert telemetry["metadata"]["timestamp_scope"] == (
        expected["metadata"]["timestamp_scope"]
    )
    assert telemetry["raw_values_preserved"] is True

    recognized_sensors = {
        item["sensor_raw"]: item
        for item in profile["recognized_sensors"]
    }
    telemetry_by_name = {
        item["metric_name_raw"]: item
        for item in telemetry["records"]
    }
    expected_names = {item["raw_name"] for item in expected["sensors"]}
    assert set(recognized_sensors) == expected_names
    assert set(telemetry_by_name) == expected_names

    for sensor in expected["sensors"]:
        recognized = recognized_sensors[sensor["raw_name"]]
        record = telemetry_by_name[sensor["raw_name"]]
        assert recognized["sensor_id"] == sensor["sensor_id"]
        assert recognized["category"] == sensor["category"]
        assert record["canonical_metric"] == sensor["canonical_metric"]
        assert record["canonical_attribute"] == sensor["canonical_attribute"]
        assert record["value_raw"] == sensor["value_raw"]
        assert record["unit_raw"] == sensor["unit_raw"]
        assert record["unit_normalized"] == sensor["unit_normalized"]
        assert record["unit_compatibility"] == "compatible"
        assert record["attributes"]["hardware.device_label"] == sensor["device"]
        assert record["source_filename"] == case["fixture"]
        assert record["source_row"] >= 2
        assert record["metric_name_raw"] == sensor["raw_name"]


def test_hardware_benchmark_records_analyzer_versions_and_rejects_extra_metrics():
    _, case, _, result = _benchmark_case()
    expected_names = {
        item["raw_name"] for item in case["expected"]["sensors"]
    }
    telemetry = result["telemetry"]
    specialized = result["specialized_hardware_analysis"]

    assert {item["metric_name_raw"] for item in telemetry["records"]} == (
        expected_names
    )
    assert all(
        item["input_validation"]["valid"]
        for item in specialized["analyzers"]
    )
    assert specialized["analyzer_count"] == 10
    assert specialized["orchestrator_id"] == "specialized_hardware_analysis"
    assert specialized["orchestrator_version"]
    assert len(specialized["analyzer_versions"]) == 10
    assert all(
        item["analyzer_version"]
        == specialized["analyzer_versions"][item["analyzer_id"]]
        for item in specialized["analyzers"]
    )


def test_qa_evaluator_reports_ground_truth_metrics_by_hardware_group():
    suite, case, dataframe, result = _benchmark_case()
    case_result = evaluate_hardware_qa_case(case, dataframe, result)
    report = build_hardware_qa_report(suite, [case_result])

    assert report["evaluation_status"] == "baseline_regression_only"
    assert report["target_status"] == "not_certified"
    assert report["case_count"] == 1
    assert report["passed_case_count"] == 1
    assert report["failed_case_ids"] == []

    metrics = report["metrics"]
    assert metrics["file_parsing_accuracy"]["numerator"] == 1
    assert metrics["file_parsing_accuracy"]["denominator"] == 1
    assert metrics["hardware_topic_classification_accuracy"]["observed_rate"] == 1
    assert metrics["attribute_mapping_accuracy"]["numerator"] == 6
    assert metrics["attribute_mapping_accuracy"]["denominator"] == 6
    assert metrics["unit_normalization_accuracy"]["numerator"] == 6
    assert metrics["critical_evidence_traceability"]["numerator"] == 6
    assert metrics["critical_evidence_traceability"]["by_group"]["cpu_processor"][
        "denominator"
    ] == 2
    assert metrics["critical_issue_detection_accuracy"]["observed_rate"] is None
    assert metrics["critical_issue_detection_accuracy"][
        "certification_status"
    ] == "not_measured"
    assert metrics["unsupported_claim_rate"]["observed_rate"] is None
    assert metrics["unsupported_claim_rate"]["target_comparison"] == "not_measured"


def test_qa_evaluator_keeps_execution_failures_in_metric_denominators():
    suite = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    case = suite["cases"][0]
    failed_case = failed_hardware_qa_case(
        case,
        error_type="ParserError",
    )
    report = build_hardware_qa_report(suite, [failed_case])

    assert report["failed_case_ids"] == [case["case_id"]]
    assert report["metrics"]["file_parsing_accuracy"]["denominator"] == 1
    assert report["metrics"]["attribute_mapping_accuracy"]["denominator"] == 6
    assert report["metrics"]["attribute_mapping_accuracy"]["numerator"] == 0
    assert report["cases"][0]["error_type"] == "ParserError"


def test_sas_benchmark_reports_confusion_metrics_without_certification():
    suite = json.loads(BENCHMARK_PATH.read_text(encoding="utf-8"))
    report = build_hardware_qa_report(suite, [])

    evaluation = report["classification_evaluation"]
    assert evaluation["overall"]["confusion_matrix"] == {
        "true_positive": 1,
        "false_positive": 0,
        "true_negative": 1,
        "false_negative": 0,
    }
    assert evaluation["overall"]["precision"] == 1
    assert evaluation["overall"]["recall"] == 1
    assert evaluation["overall"]["f1_score"] == 1
    assert evaluation["overall"]["false_positive_rate"] == 0
    assert evaluation["overall"]["false_negative_rate"] == 0
    assert evaluation["overall"]["certification_status"] == (
        "baseline_not_certified"
    )
