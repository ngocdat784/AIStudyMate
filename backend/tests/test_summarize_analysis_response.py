from scripts.summarize_analysis_response import build_summary_report


def test_summary_report_extracts_compact_hardware_analysis_fields():
    response = {
        "analysis_type": "hardware_analysis",
        "title": "Hardware test",
        "summary": "Analysis complete.",
        "ai_status": "not_configured",
        "analysis_history_id": "history-1",
        "dataset_classification": {
            "hardware_domains": ["cpu_processor", "power_thermal"],
        },
        "hardware_profile": {
            "recognized_sensors": [{
                "sensor_raw": "CPU Package Temperature",
                "sensor_id": "cpu_package_temperature",
                "unit": "Cel",
                "category": "cpu_processor",
                "unused_detail": "not retained",
            }],
            "data_quality": {
                "status": "passed",
                "row_count": 6,
                "completeness": {"status": "passed"},
                "validity": {"status": "passed"},
                "consistency": {"status": "passed"},
                "uniqueness": {"status": "passed"},
                "temporal_integrity": {"status": "not_evaluated"},
            },
        },
        "domain_analyses": {
            "cpu": {"summary": "Three CPU readings."},
            "gpu": {"summary": "Two GPU readings.", "details": ["omitted"]},
        },
        "analysis_routing": {
            "status": "completed",
            "selected_analyzer_ids": ["cpu", "thermal"],
            "decisions": [{
                "analyzer_id": "cpu",
                "status": "selected",
                "reason": "supported_fields_present",
                "matched_fields": ["CPU Temperature"],
                "missing_fields": [],
                "missing_units": [],
                "unused_detail": "not retained",
            }],
        },
        "analysis_execution": {
            "nodes": [{
                "node_id": "analyzer:cpu",
                "status": "completed",
                "errors": [],
                "unused_detail": "not retained",
            }],
        },
        "warnings": ["Review temporal coverage."],
        "evidence_traceability": {
            "status": "available",
            "reference_count": 59,
            "reason": None,
        },
    }

    report = build_summary_report(response)

    assert report["analysis_type"] == "hardware_analysis"
    assert report["dataset_domains"] == ["cpu_processor", "power_thermal"]
    assert report["sensors"] == [{
        "sensor_raw": "CPU Package Temperature",
        "sensor_id": "cpu_package_temperature",
        "unit": "Cel",
        "category": "cpu_processor",
    }]
    assert report["data_quality"] == {
        "status": "passed",
        "row_count": 6,
        "completeness": "passed",
        "validity": "passed",
        "consistency": "passed",
        "uniqueness": "passed",
        "temporal_integrity": "not_evaluated",
    }
    assert report["domains"] == {
        "cpu": {"summary": "Three CPU readings."},
        "gpu": {"summary": "Two GPU readings."},
    }
    assert report["routing"]["decisions"] == [{
        "analyzer": "cpu",
        "status": "selected",
        "reason": "supported_fields_present",
        "matched": ["CPU Temperature"],
        "missing": [],
        "missing_units": [],
    }]
    assert report["execution"] == [{
        "node": "analyzer:cpu",
        "status": "completed",
        "errors": [],
    }]
    assert report["evidence_traceability"] == {
        "status": "available",
        "reference_count": 59,
        "total_evidence_count": 59,
    }


def test_summary_report_handles_optional_fields_and_items_wrappers():
    report = build_summary_report({
        "analysis_type": "hardware_analysis",
        "analysis_routing": {
            "selected_analyzer_ids": {"items": ["cpu"]},
            "decisions": {"items": []},
        },
        "analysis_execution": {"nodes": {"items": []}},
        "hardware_profile": {
            "recognized_sensors": {"items": []},
            "data_quality": {},
        },
        "dataset_classification": {"hardware_domains": {"items": ["cpu"]}},
        "domain_analyses": {"cpu": "unexpected shape"},
    })

    assert report["routing"]["selected"] == ["cpu"]
    assert report["routing"]["decisions"] == []
    assert report["execution"] == []
    assert report["sensors"] == []
    assert report["dataset_domains"] == ["cpu"]
    assert report["domains"] == {}
    assert report["evidence_traceability"] == {}


def test_summary_report_is_safe_for_other_response_shapes():
    report = build_summary_report({"status": "completed"})

    assert report["analysis_type"] is None
    assert report["data_quality"]["status"] is None
    assert report["routing"]["decisions"] == []
    assert report["warnings"] == []
