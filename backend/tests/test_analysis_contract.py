from app.services.analysis_history_service import (
    prepare_analysis_history_payload,
)


def test_history_contract_uses_operation_type_and_collects_nested_evidence():
    analysis_type, algorithm_version, result, evidence = (
        prepare_analysis_history_payload(
            analysis_type="hardware_analysis",
            algorithm_version="hardware-upload-v2",
            result_data={
                "analysis_type": "hardware_inventory",
                "status": "completed",
                "evidence": [{"evidence_id": "EV-1"}],
                "findings": [{"type": "interpretation"}],
                "specialized_hardware_analysis": {
                    "analyzer_rule_versions": {"cpu": "1.0.0"},
                    "analyzers": [{
                        "evidence": [{"evidence_id": "EV-2"}],
                    }],
                },
                "hardware_standards": {"rule_version": "1.1.0"},
            },
        )
    )

    assert analysis_type == "hardware_analysis"
    assert result["analysis_type"] == analysis_type
    assert algorithm_version == "hardware-upload-v2"
    assert {item["evidence_id"] for item in evidence} == {"EV-1", "EV-2"}
    assert result["evidence"] == evidence
    assert result["evidence_traceability"]["reference_count"] == 2
    assert result["analysis_contract"]["execution_status"] == "completed"
    assert result["analysis_contract"]["rule_versions"] == {
        "cpu": "1.0.0",
        "hardware_standards": "1.1.0",
    }
    assert result["analysis_contract"]["deterministic_calculations"] == (
        "python_owned"
    )
    assert result["analysis_contract"]["correlation_is_causation"] is False
    assert result["analysis_contract"][
        "standard_detection_confirms_compliance"
    ] is False
    assert result["analysis_contract"]["accuracy_claim_status"] == (
        "uncertified_without_reviewed_ground_truth"
    )
    assert result["findings"][0]["evidence_status"] == "not_available"
    assert result["findings"][0]["evidence_explanation"]


def test_history_contract_reports_missing_evidence_and_data_separately():
    analysis_type, algorithm_version, result, evidence = (
        prepare_analysis_history_payload(
            analysis_type="predictive_intelligence",
            result_data={"status": "insufficient_data"},
        )
    )

    assert analysis_type == "predictive_intelligence"
    assert algorithm_version is None
    assert evidence == []
    assert result["analysis_contract"]["execution_status"] == (
        "insufficient_data"
    )
    assert result["analysis_contract"]["evidence_status"] == "not_available"
    assert result["evidence_traceability"]["reason"]
    assert result["analysis_contract"]["rule_version_status"] == (
        "not_recorded"
    )
