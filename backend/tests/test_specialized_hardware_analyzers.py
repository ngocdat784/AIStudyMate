import pandas as pd

from app.services.hardware_service import analyze_hardware_dataframe
from app.services.specialized_hardware_analyzers import (
    analyze_specialized_hardware,
    get_specialized_analyzer_schemas,
)


def _analyzer(result: dict, analyzer_id: str) -> dict:
    return next(
        item
        for item in result["analyzers"]
        if item["analyzer_id"] == analyzer_id
    )


def test_all_ten_analyzers_have_distinct_inputs_and_shared_output_schema():
    schemas = get_specialized_analyzer_schemas()
    result = analyze_specialized_hardware(
        pd.DataFrame({"Description": ["unrelated text"]})
    )

    input_schemas = schemas["input_schemas"]
    assert len(input_schemas) == 10
    assert len({
        schema["$id"] for schema in input_schemas.values()
    }) == 10
    assert result["analyzer_count"] == 10
    assert result["orchestrator_id"] == "specialized_hardware_analysis"
    assert result["orchestrator_version"] == "1.0.0"
    assert set(result["analyzer_versions"]) == {
        "cpu",
        "gpu",
        "memory",
        "storage",
        "firmware",
        "connectivity",
        "power",
        "thermal",
        "diagnostic",
        "performance",
    }
    assert all(
        item["output_schema_id"] == schemas["output_schema"]["$id"]
        for item in result["analyzers"]
    )
    assert all(
        item["analyzer_version"] == result["analyzer_versions"][item["analyzer_id"]]
        for item in result["analyzers"]
    )
    assert all(
        item["status"] == "insufficient_data"
        for item in result["analyzers"]
    )


def test_positive_memory_errors_create_a_warning_without_index_errors():
    result = analyze_specialized_hardware(
        pd.DataFrame({"Memory Errors": [1]})
    )
    memory = _analyzer(result, "memory")

    assert memory["status"] == "completed"
    assert any(
        item["rule_id"] == "memory_errors_reported"
        for item in memory["anomalies"]
    )


def test_power_limit_comparison_requires_matching_explicit_units():
    mismatched = analyze_specialized_hardware(
        pd.DataFrame({
            "Output Power (W)": [900],
            "Power Limit (kW)": [0.75],
        })
    )
    matching = analyze_specialized_hardware(
        pd.DataFrame({
            "Output Power (W)": [900],
            "Power Limit (W)": [750],
        })
    )

    assert not any(
        item["id"] == "power_limit_exceeded"
        for item in _analyzer(mismatched, "power")["findings"]
    )
    assert any(
        item["id"] == "power_limit_exceeded"
        for item in _analyzer(matching, "power")["findings"]
    )


def test_temperature_checks_do_not_compare_or_aggregate_mixed_units():
    result = analyze_specialized_hardware(
        pd.DataFrame({
            "Sensor": [
                "CPU Package Temperature",
                "CPU Package Temperature",
            ],
            "Value": [90, 105],
            "Unit": ["deg C", "deg F"],
            "Device": ["Intel Core i7", "Intel Core i7"],
        })
    )
    cpu = _analyzer(result, "cpu")
    thermal = _analyzer(result, "thermal")
    summary = thermal["metrics"]["cpu.package_temperature"]

    assert summary["numeric_aggregation_status"] == "not_comparable_units"
    assert summary["maximum"] is None
    assert not any(
        item["rule_id"] == "cpu_package_temperature_screen"
        for item in cpu["anomalies"]
    )


def test_hardware_service_includes_traceable_specialized_analysis():
    result = analyze_hardware_dataframe(
        pd.DataFrame({
            "Sensor": ["CPU Package Temperature"],
            "Value": [87],
            "Unit": ["deg C"],
            "Device": ["Intel Core i7"],
        })
    )
    suite = result["specialized_hardware_analysis"]
    cpu = _analyzer(suite, "cpu")

    assert suite["analyzer_count"] == 10
    assert "cpu.package_temperature" in cpu["attributes_present"]
    assert cpu["evidence"][0]["source_row"] == 2
    assert cpu["evidence"][0]["raw_value"] == 87
