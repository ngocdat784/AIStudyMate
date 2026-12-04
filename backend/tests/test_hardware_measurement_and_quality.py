import pytest
import pandas as pd

from app.services.hardware_data_quality import classify_value_state
from app.services.hardware_knowledge_base import profile_hardware_dataframe
from app.services.hardware_measurement_intelligence import (
    normalize_measurement,
    unit_from_header,
)


def test_measurement_conversion_requires_explicit_compatible_units():
    fahrenheit = normalize_measurement(
        86,
        "F",
        expected_dimension="temperature",
    )
    assert fahrenheit["normalized_value"] == pytest.approx(30)
    assert fahrenheit["normalized_unit"] == "Cel"
    assert fahrenheit["conversion_applied"] is True
    assert fahrenheit["conversion_method"] == "scale_offset"
    assert fahrenheit["conversion_rule_id"]
    assert fahrenheit["conversion_rule_version"] == "1.4.0"
    assert fahrenheit["raw_value"] == 86
    assert fahrenheit["raw_unit"] == "F"

    gigabytes = normalize_measurement(
        2,
        "GB",
        expected_dimension="information",
    )
    assert gigabytes["normalized_value"] == 2_000_000_000
    assert gigabytes["normalized_unit"] == "By"

    incompatible = normalize_measurement(
        86,
        "W",
        expected_dimension="temperature",
    )
    assert incompatible["status"] == "incompatible_unit"
    assert incompatible["normalized_value"] is None

    conflicting = normalize_measurement(
        "86 F",
        "C",
        expected_dimension="temperature",
    )
    assert conflicting["status"] == "conflicting_units"
    assert conflicting["embedded_unit"] == "F"

    ambiguous = normalize_measurement(
        1,
        "gb/s",
        expected_dimension="data_rate",
    )
    assert ambiguous["status"] == "ambiguous_unit"
    assert ambiguous["normalized_value"] is None

    assert unit_from_header("CPU Temperature C") == "C"
    assert unit_from_header("GPU Transfer (GB/s)") == "GB/s"


def test_hardware_data_quality_distinguishes_value_states_and_checks_integrity():
    dataframe = pd.DataFrame({
        "Device ID": ["HW-001", "HW-001"],
        "CPU Model": ["Xeon", "Xeon"],
        "CPU Temperature C": [0, "not measured"],
        "GPU Model": [None, None],
        "GPU Temperature F": [86, 95],
        "RAM Capacity GB": [64, "unknown"],
        "BIOS Date": ["2024-01-01", "2024-01-02"],
        "Observation Timestamp": ["2024-01-01T10:00:00Z", "bad-time"],
        "Plant ID": ["P-1", "P-2"],
    })
    profile = profile_hardware_dataframe(
        dataframe,
        reference_context={"valid_plant_ids": ["P-1"]},
    )
    quality = profile["data_quality"]

    assert classify_value_state(0) == "present"
    assert classify_value_state(None) == "null"
    assert classify_value_state("not applicable") == "not_applicable"
    assert classify_value_state("unknown") == "unknown"
    assert classify_value_state("invalid") == "invalid"
    assert classify_value_state("not measured") == "not_measured"

    cpu_temperature = next(
        item
        for item in profile["measurement_normalizations"]
        if item["source_column"] == "CPU Temperature C"
        and item["source_row"] == 2
    )
    gpu_temperature = next(
        item
        for item in profile["measurement_normalizations"]
        if item["source_column"] == "GPU Temperature F"
        and item["source_row"] == 2
    )
    assert cpu_temperature["raw_value"] == 0
    assert cpu_temperature["normalized_value"] == 0
    assert gpu_temperature["normalized_value"] == pytest.approx(30)
    assert gpu_temperature["normalized_unit"] == "Cel"
    assert gpu_temperature["conversion_method"] == "scale_offset"
    assert gpu_temperature["conversion_rule_version"] == "1.4.0"

    assert quality["uniqueness"]["duplicate_count"] == 0
    assert any(
        item["type"] == "gpu_measurement_without_gpu_identity"
        for item in quality["consistency"]["findings"]
    )
    assert any(
        item["type"] == "invalid_timestamp"
        for item in quality["temporal_integrity"]["findings"]
    )
    assert quality["temporal_integrity"]["timestamp_column"] == (
        "Observation Timestamp"
    )
    assert any(
        item["type"] == "unknown_plant_reference"
        and item["plant_id"] == "P-2"
        for item in quality["referential_integrity"]["findings"]
    )
    assert quality["referential_integrity"]["status"] == "issues_detected"

    inventory_quality = profile_hardware_dataframe(
        pd.DataFrame({
            "Device ID": ["HW-001", "HW-001"],
            "CPU Model": ["Xeon", "Xeon"],
        })
    )["data_quality"]
    assert inventory_quality["uniqueness"]["duplicate_count"] == 1
