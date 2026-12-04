from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.services.analysis_capabilities.registry_loader import load_default_registry
from app.services.analysis_router import route_analysis
from app.services.file_profiling import profile_file


def _classification_summary(samples: list[dict[str, bool]]) -> dict[str, Any]:
    true_positive = sum(
        sample["expected"] and sample["predicted"]
        for sample in samples
    )
    false_positive = sum(
        not sample["expected"] and sample["predicted"]
        for sample in samples
    )
    true_negative = sum(
        not sample["expected"] and not sample["predicted"]
        for sample in samples
    )
    false_negative = sum(
        sample["expected"] and not sample["predicted"]
        for sample in samples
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
    f1 = (
        2 * precision * recall / (precision + recall)
        if precision is not None
        and recall is not None
        and precision + recall > 0
        else 0.0
        if precision == 0 or recall == 0
        else None
    )
    return {
        "sample_count": len(samples),
        "confusion_matrix": {
            "true_positive": true_positive,
            "false_positive": false_positive,
            "true_negative": true_negative,
            "false_negative": false_negative,
        },
        "precision": precision,
        "recall": recall,
        "f1_score": f1,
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
    }


def evaluate_analysis_routing_cases(
    suite: dict[str, Any],
) -> dict[str, Any]:
    cases = suite.get("cases")
    if not isinstance(cases, list):
        raise ValueError("Routing evaluation suite must contain a cases list.")
    case_ids = [case.get("case_id") for case in cases]
    if any(not isinstance(case_id, str) or not case_id for case_id in case_ids):
        raise ValueError("Each routing evaluation case needs a case_id.")
    if len(case_ids) != len(set(case_ids)):
        raise ValueError("Routing evaluation case IDs must be unique.")

    registry = load_default_registry()
    analyzer_ids = sorted(
        contract.analyzer_id for contract in registry.list_contracts()
    )
    evaluated_cases = []
    samples_by_analyzer = {analyzer_id: [] for analyzer_id in analyzer_ids}
    for case in cases:
        expected = set(case.get("expected_selected_analyzer_ids", []))
        unknown = expected - set(analyzer_ids)
        if unknown:
            raise ValueError(
                f"Case {case['case_id']} contains unknown analyzer IDs: "
                f"{sorted(unknown)}"
            )
        try:
            content = case["content"].encode("utf-8")
            profile = profile_file(case["filename"], content)
            routing = route_analysis(
                profile,
                custom_prompt=case.get("custom_prompt"),
            )
            predicted = set(routing["selected_analyzer_ids"])
            error_type = None
        except (KeyError, OSError, TypeError, ValueError) as error:
            predicted = set()
            routing = {
                "status": "failed",
                "selected_analyzer_ids": [],
                "decisions": [],
            }
            error_type = type(error).__name__
        false_activations = sorted(predicted - expected)
        missed_selections = sorted(expected - predicted)
        evaluated_cases.append({
            "case_id": case["case_id"],
            "expected_selected_analyzer_ids": sorted(expected),
            "predicted_selected_analyzer_ids": sorted(predicted),
            "false_activations": false_activations,
            "missed_selections": missed_selections,
            "exact_match": error_type is None and predicted == expected,
            "routing_status": routing["status"],
            "error_type": error_type,
        })
        if error_type is None:
            for analyzer_id in analyzer_ids:
                samples_by_analyzer[analyzer_id].append({
                    "expected": analyzer_id in expected,
                    "predicted": analyzer_id in predicted,
                })

    per_analyzer = {
        analyzer_id: _classification_summary(samples)
        for analyzer_id, samples in sorted(samples_by_analyzer.items())
    }
    all_samples = [
        sample
        for samples in samples_by_analyzer.values()
        for sample in samples
    ]
    exact_match_count = sum(case["exact_match"] for case in evaluated_cases)
    return {
        "suite_id": suite.get("suite_id", "analysis-routing"),
        "suite_version": suite.get("suite_version", "1.0.0"),
        "evaluation_status": "baseline_regression_only",
        "certification_status": "not_certified",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "case_count": len(evaluated_cases),
        "failed_case_count": sum(
            case["error_type"] is not None
            for case in evaluated_cases
        ),
        "exact_match_count": exact_match_count,
        "exact_match_rate": (
            exact_match_count / len(evaluated_cases)
            if evaluated_cases
            else None
        ),
        "false_activation_count": sum(
            len(case["false_activations"])
            for case in evaluated_cases
        ),
        "per_analyzer": per_analyzer,
        "overall": _classification_summary(all_samples),
        "cases": evaluated_cases,
        "certification_note": (
            "Metrics describe only the labeled regression cases in this "
            "suite; passing them is not a statistical accuracy certification."
        ),
    }
