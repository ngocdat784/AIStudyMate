from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from typing import Any

import pandas as pd

from app.services.hardware_standards import detect_hardware_standards

_TARGET_TO_METRIC = {
    "file_parsing_accuracy": "file_parsing_accuracy",
    "hardware_topic_classification_accuracy": (
        "hardware_topic_classification_accuracy"
    ),
    "attribute_mapping_accuracy": "attribute_mapping_accuracy",
    "unit_normalization_accuracy": "unit_normalization_accuracy",
    "critical_evidence_traceability": "critical_evidence_traceability",
    "multi_topic_classification_accuracy": (
        "multi_topic_classification_accuracy"
    ),
    "analysis_schema_validity": "analysis_schema_validity",
    "unsupported_claim_rate": "unsupported_claim_rate",
    "critical_issue_detection_accuracy": "critical_issue_detection_accuracy",
}


def _check(
    checks: dict[str, bool],
    name: str,
    passed: bool,
) -> None:
    checks[name] = bool(passed)


def evaluate_hardware_qa_case(
    case: dict[str, Any],
    dataframe: pd.DataFrame,
    analysis: dict[str, Any],
) -> dict[str, Any]:
    expected = case["expected"]
    checks: dict[str, bool] = {}
    _check(
        checks,
        "row_count",
        len(dataframe.index) == expected["row_count"],
    )
    _check(
        checks,
        "column_count",
        len(dataframe.columns) == expected["column_count"],
    )
    _check(
        checks,
        "domain",
        analysis.get("dataset_classification", {}).get("domain")
        == expected["domain"],
    )

    profile = analysis.get("hardware_profile", {})
    expected_categories = set(expected["hardware_categories"])
    actual_categories = set(profile.get("hardware_categories", []))
    _check(
        checks,
        "hardware_categories",
        actual_categories == expected_categories,
    )

    recognized_sensors = {
        item.get("sensor_raw"): item
        for item in profile.get("recognized_sensors", [])
    }
    telemetry = analysis.get("telemetry", {})
    telemetry_records = {
        item.get("metric_name_raw"): item
        for item in telemetry.get("records", [])
    }
    sensor_checks: dict[str, dict[str, bool]] = {}
    sensor_categories: dict[str, str] = {}
    for sensor in expected.get("sensors", []):
        sensor_name = sensor["raw_name"]
        sensor_categories[sensor_name] = sensor["category"]
        recognized = recognized_sensors.get(sensor_name, {})
        record = telemetry_records.get(sensor_name, {})
        checks_for_sensor = {
            "sensor_id": recognized.get("sensor_id") == sensor["sensor_id"],
            "category": recognized.get("category") == sensor["category"],
            "canonical_metric": (
                record.get("canonical_metric")
                == sensor["canonical_metric"]
            ),
            "canonical_attribute": (
                record.get("canonical_attribute")
                == sensor["canonical_attribute"]
            ),
            "unit_raw": record.get("unit_raw") == sensor["unit_raw"],
            "unit_normalized": (
                record.get("unit_normalized") == sensor["unit_normalized"]
                and record.get("unit_compatibility") == "compatible"
            ),
            "evidence": (
                record.get("source_filename") == case["fixture"]
                and record.get("source_row") is not None
                and record.get("source_row") >= 2
                and record.get("value_raw") == sensor["value_raw"]
                and record.get("attributes", {}).get(
                    "hardware.device_label"
                )
                == sensor["device"]
            ),
        }
        sensor_checks[sensor_name] = checks_for_sensor

    record_validation = telemetry.get("record_validation", {})
    specialized = analysis.get("specialized_hardware_analysis") or {}
    analyzers = specialized.get("analyzers", [])
    schemas_valid = (
        record_validation.get("status") == "valid"
        and record_validation.get("valid_record_count")
        == expected["row_count"]
        and bool(analyzers)
        and all(
            analyzer.get("input_validation", {}).get("valid") is True
            for analyzer in analyzers
        )
    )
    _check(checks, "analysis_schema_validity", schemas_valid)

    metadata_expected = expected.get("metadata")
    if metadata_expected:
        metadata = telemetry.get("metadata", {})
        metadata_valid = (
            metadata.get("resource_attributes", {}).get("host.name")
            == metadata_expected.get("host")
            and metadata.get("collection_timestamp_raw")
            == metadata_expected.get("collection_timestamp_raw")
            and metadata.get("timestamp_scope")
            == metadata_expected.get("timestamp_scope")
        )
        _check(checks, "document_metadata", metadata_valid)

    topics = sorted(expected_categories)
    case_groups = set(case.get("groups", []))
    groups = sorted(case_groups | expected_categories)
    case_result = {
        "case_id": case["case_id"],
        "fixture": case["fixture"],
        "format": case["format"],
        "groups": groups,
        "case_groups": sorted(case_groups),
        "checks": checks,
        "sensor_checks": sensor_checks,
        "sensor_categories": sensor_categories,
        "passed": all(checks.values())
        and all(
            all(item.values())
            for item in sensor_checks.values()
        ),
        "expected_hardware_topics": topics,
    }
    return case_result


def failed_hardware_qa_case(
    case: dict[str, Any],
    *,
    error_type: str,
) -> dict[str, Any]:
    return {
        "case_id": case["case_id"],
        "fixture": case["fixture"],
        "format": case["format"],
        "groups": sorted(set(case.get("groups", []))),
        "case_groups": sorted(set(case.get("groups", []))),
        "checks": {
            "row_count": False,
            "column_count": False,
            "domain": False,
            "hardware_categories": False,
            "analysis_schema_validity": False,
        },
        "sensor_checks": {
            sensor["raw_name"]: {
                "sensor_id": False,
                "category": False,
                "canonical_metric": False,
                "canonical_attribute": False,
                "unit_raw": False,
                "unit_normalized": False,
                "evidence": False,
            }
            for sensor in case["expected"].get("sensors", [])
        },
        "sensor_categories": {
            sensor["raw_name"]: sensor["category"]
            for sensor in case["expected"].get("sensors", [])
        },
        "expected_hardware_topics": case["expected"].get(
            "hardware_categories",
            [],
        ),
        "passed": False,
        "error_type": error_type,
    }


def _classification_summary(
    results: list[dict[str, Any]],
) -> dict[str, Any]:
    true_positive = sum(
        item["expected"] and item["predicted"] for item in results
    )
    false_positive = sum(
        not item["expected"] and item["predicted"] for item in results
    )
    true_negative = sum(
        not item["expected"] and not item["predicted"] for item in results
    )
    false_negative = sum(
        item["expected"] and not item["predicted"] for item in results
    )
    precision_denominator = true_positive + false_positive
    recall_denominator = true_positive + false_negative
    negative_denominator = false_positive + true_negative
    precision = (
        true_positive / precision_denominator
        if precision_denominator
        else None
    )
    recall = (
        true_positive / recall_denominator
        if recall_denominator
        else None
    )
    f1_score = (
        2 * precision * recall / (precision + recall)
        if precision is not None
        and recall is not None
        and precision + recall > 0
        else 0.0
        if precision == 0 or recall == 0
        else None
    )
    return {
        "sample_count": len(results),
        "confusion_matrix": {
            "true_positive": true_positive,
            "false_positive": false_positive,
            "true_negative": true_negative,
            "false_negative": false_negative,
        },
        "precision": precision,
        "recall": recall,
        "f1_score": f1_score,
        "false_positive_rate": (
            false_positive / negative_denominator
            if negative_denominator
            else None
        ),
        "false_negative_rate": (
            false_negative / recall_denominator
            if recall_denominator
            else None
        ),
        "certification_status": (
            "baseline_not_certified" if results else "not_measured"
        ),
    }


def evaluate_hardware_binary_cases(
    cases: list[dict[str, Any]],
) -> dict[str, Any]:
    evaluated = []
    for case in cases:
        target = case["target_id"]
        result = detect_hardware_standards(text=case["text"])
        evaluated.append({
            "case_id": case["case_id"],
            "task": case["task"],
            "expected": bool(case["expected_detected"]),
            "predicted": target in result["detected_ids"],
            "target_id": target,
            "detected_ids": result["detected_ids"],
            "group": case.get("group", "hardware_standards"),
        })

    tasks: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in evaluated:
        tasks[item["task"]].append(item)
    return {
        "cases": evaluated,
        "by_task": {
            task: _classification_summary(task_cases)
            for task, task_cases in sorted(tasks.items())
        },
        "overall": _classification_summary(evaluated),
        "policy": (
            "Metrics are calculated only from labeled cases in this suite. "
            "A small regression suite is not a statistical accuracy certification."
        ),
    }


def _rate_summary(
    samples: list[dict[str, Any]],
    target: dict[str, Any] | None,
    *,
    certification_status: str,
) -> dict[str, Any]:
    numerator = sum(sample["passed"] for sample in samples)
    denominator = len(samples)
    rate = numerator / denominator if denominator else None
    target_comparison = "not_measured"
    if rate is not None and target is not None:
        threshold = target["threshold"]
        operator = target["operator"]
        if operator == ">=":
            target_comparison = (
                "meets_target" if rate >= threshold else "below_target"
            )
        elif operator == "<=":
            target_comparison = (
                "meets_target" if rate <= threshold else "above_target"
            )
        elif operator == "==":
            target_comparison = (
                "meets_target" if rate == threshold else "below_target"
            )
        else:
            raise ValueError(f"Unsupported KPI target operator: {operator}")
    return {
        "numerator": numerator,
        "denominator": denominator,
        "observed_rate": rate,
        "target": target,
        "target_comparison": target_comparison,
        "certification_status": (
            certification_status if denominator else "not_measured"
        ),
    }


def build_hardware_qa_report(
    suite: dict[str, Any],
    case_results: list[dict[str, Any]],
) -> dict[str, Any]:
    targets = suite.get("targets", {})
    observations: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for result in case_results:
        groups = result.get("groups", [])
        case_groups = set(result.get("case_groups", groups))
        observations["file_parsing_accuracy"].append({
            "passed": all(
                result["checks"].get(name, False)
                for name in ("row_count", "column_count")
            ),
            "groups": groups,
            "case_id": result["case_id"],
        })
        observations["hardware_topic_classification_accuracy"].append({
            "passed": all(
                result["checks"].get(name, False)
                for name in ("domain", "hardware_categories")
            ),
            "groups": groups,
            "case_id": result["case_id"],
        })
        observations["analysis_schema_validity"].append({
            "passed": result["checks"].get(
                "analysis_schema_validity",
                False,
            ),
            "groups": groups,
            "case_id": result["case_id"],
        })

        if len(result.get("expected_hardware_topics", [])) > 1:
            observations["multi_topic_classification_accuracy"].append({
                "passed": result["checks"].get(
                    "hardware_categories",
                    False,
                ),
                "groups": groups,
                "case_id": result["case_id"],
            })

        for sensor_name, checks in result.get("sensor_checks", {}).items():
            sensor_category = result.get(
                "sensor_categories",
                {},
            ).get(sensor_name)
            sensor_groups = sorted(
                case_groups
                | (
                    {sensor_category}
                    if isinstance(sensor_category, str)
                    else set()
                )
            )
            for metric, check_names in (
                (
                    "attribute_mapping_accuracy",
                    ("sensor_id", "category", "canonical_metric", "canonical_attribute"),
                ),
                (
                    "unit_normalization_accuracy",
                    ("unit_raw", "unit_normalized"),
                ),
                ("critical_evidence_traceability", ("evidence",)),
            ):
                observations[metric].append({
                    "passed": all(checks.get(name, False) for name in check_names),
                    "groups": sorted(sensor_groups),
                    "case_id": result["case_id"],
                    "sensor": sensor_name,
                })

    metrics: dict[str, Any] = {}
    for target_name, metric_name in _TARGET_TO_METRIC.items():
        target = targets.get(target_name)
        if metric_name == "unsupported_claim_rate":
            samples = []
            certification_status = "no_reviewed_claim_ground_truth"
        elif metric_name == "critical_issue_detection_accuracy":
            samples = []
            certification_status = "no_labeled_critical_fault_cases"
        else:
            samples = observations.get(metric_name, [])
            certification_status = "observed_not_certified"

        summary = _rate_summary(
            samples,
            target,
            certification_status=certification_status,
        )
        group_names = sorted({
            group
            for sample in samples
            for group in sample["groups"]
        })
        summary["by_group"] = {
            group: _rate_summary(
                [
                    sample
                    for sample in samples
                    if group in sample["groups"]
                ],
                target,
                certification_status="observed_not_certified",
            )
            for group in group_names
        }
        metrics[metric_name] = summary

    failed_cases = [
        result["case_id"]
        for result in case_results
        if not result["passed"]
    ]
    binary_evaluation = evaluate_hardware_binary_cases(
        suite.get("binary_evaluation_cases", [])
    )
    return {
        "suite_id": suite["suite_id"],
        "suite_version": suite["suite_version"],
        "evaluation_status": "baseline_regression_only",
        "target_status": "not_certified",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "case_count": len(case_results),
        "passed_case_count": len(case_results) - len(failed_cases),
        "failed_case_ids": failed_cases,
        "metrics": metrics,
        "classification_evaluation": binary_evaluation,
        "cases": case_results,
        "coverage_matrix": suite.get("coverage_matrix", []),
        "coverage_gaps": suite.get("coverage_gaps", []),
        "certification_note": suite.get("certification_note"),
    }
