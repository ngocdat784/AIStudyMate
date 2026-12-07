import pytest

from app.services.analysis_routing_evaluator import (
    evaluate_analysis_routing_cases,
)
from app.services.hardware_knowledge_base import load_knowledge_json


def test_routing_ground_truth_reports_false_activations_and_metrics() -> None:
    suite = load_knowledge_json(
        "evaluations/analysis_routing_ground_truth.json"
    )

    report = evaluate_analysis_routing_cases(suite)

    assert report["evaluation_status"] == "baseline_regression_only"
    assert report["certification_status"] == "not_certified"
    assert report["suite_version"] == "1.1.0"
    assert report["case_count"] == len(suite["cases"])
    assert report["case_count"] >= 10
    assert report["failed_case_count"] == 0
    assert report["false_activation_count"] == 0
    assert report["overall"]["confusion_matrix"]["false_positive"] == 0
    assert all(case["exact_match"] for case in report["cases"])
    assert report["per_analyzer"]["production"]["confusion_matrix"]["true_positive"] == 1
    assert report["per_analyzer"]["quality"]["confusion_matrix"]["true_positive"] == 1


def test_failed_routing_case_is_not_counted_as_a_negative_prediction() -> None:
    report = evaluate_analysis_routing_cases({
        "cases": [{
            "case_id": "invalid-format",
            "filename": "unsupported.exe",
            "content": "not a supported dataset",
            "expected_selected_analyzer_ids": [],
        }],
    })

    assert report["failed_case_count"] == 1
    assert report["exact_match_count"] == 0
    assert report["overall"]["sample_count"] == 0


@pytest.mark.parametrize(
    ("suite", "message"),
    [
        ({"cases": "not-a-list"}, "cases list"),
        (
            {
                "cases": [
                    {"case_id": "duplicate", "content": "", "filename": "x.csv"},
                    {"case_id": "duplicate", "content": "", "filename": "x.csv"},
                ]
            },
            "unique",
        ),
        (
            {
                "cases": [{
                    "case_id": "unknown-analyzer",
                    "filename": "x.csv",
                    "content": "Device ID\nHW-01\n",
                    "expected_selected_analyzer_ids": ["not-registered"],
                }]
            },
            "unknown analyzer IDs",
        ),
    ],
)
def test_routing_evaluator_rejects_malformed_ground_truth(suite, message):
    with pytest.raises(ValueError, match=message):
        evaluate_analysis_routing_cases(suite)
