import pandas as pd

from app.services.hardware_service import analyze_hardware_dataframe
from app.services.hardware_knowledge_base import profile_hardware_dataframe
from app.services.hardware_standards import detect_hardware_standards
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


def _hardware_inventory_dataframe() -> pd.DataFrame:
    return pd.DataFrame({
        "Device ID": ["HW-001", "HW-002"],
        "CPU Manufacturer": ["Intel", "Intel"],
        "CPU Model": ["Xeon W5-2455X", "Core i9-14900K"],
        "GPU Model": ["RTX 4000 Ada", "RTX 4070"],
        "GPU Memory GB": [20, 12],
        "RAM Type": ["DDR5 ECC RDIMM", "DDR5 UDIMM"],
        "RAM Capacity GB": [64, 32],
        "RAM Speed MT/s": [4800, 5600],
        "BIOS Version": ["2.4.1", "1807"],
        "SMBIOS Version": ["3.6", "3.5"],
        "CPU Temperature C": [58, 78],
        "GPU Temperature C": [63, 74],
        "Memory Temperature C": [42, 48],
        "Storage Temperature C": [46, 61],
        "Storage Interface": ["NVMe", "SATA III"],
        "Health Status": ["Healthy", "Warning"],
    })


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
    assert result["orchestrator_version"] == "1.3.0"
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
    assert set(result["analyzer_rule_versions"]) == set(result["analyzer_versions"])
    assert all(
        item["status"] == "insufficient_data"
        for item in result["analyzers"]
    )
    assert all(
        item["rule_version"] == result["analyzer_rule_versions"][item["analyzer_id"]]
        and item["status_reason"]
        and item["contract"]["required_inputs"]
        and item["contract"]["error_behavior"]
        for item in result["analyzers"]
    )


def test_inventory_mapping_preserves_component_versions_and_temperature_evidence():
    dataframe = _hardware_inventory_dataframe()
    profile = profile_hardware_dataframe(dataframe)
    result = analyze_specialized_hardware(
        dataframe,
        hardware_profile=profile,
    )

    assert profile["column_mapping"]["BIOS Version"] == (
        "attributes.bios_version"
    )
    assert profile["column_mapping"]["SMBIOS Version"] == (
        "attributes.smbios_version"
    )
    assert profile["column_mapping"]["RAM Type"] == (
        "attributes.memory.system_type"
    )
    assert profile["column_mapping"]["RAM Capacity GB"] == (
        "attributes.memory.system_capacity"
    )
    assert profile["column_mapping"]["GPU Memory GB"] == (
        "attributes.memory.vram_capacity"
    )
    semantics = {
        item["source_column"]: item
        for item in profile["column_semantics"]
    }
    assert semantics["BIOS Version"]["data_type"] == "version"
    assert semantics["SMBIOS Version"]["canonical_field"] == "smbios_version"
    assert semantics["GPU Memory GB"]["entity"] == "gpu_memory"
    assert semantics["RAM Capacity GB"]["entity"] == "system_memory"
    assert semantics["CPU Temperature C"]["entity"] == "cpu"
    assert all(
        isinstance(item["confidence"], float)
        and 0 <= item["confidence"] <= 1
        for item in profile["column_semantics"]
    )
    components = {
        item["id"]: item
        for item in profile["taxonomy"]["detected_components"]
    }
    assert not any(
        item["column"] == "GPU Memory GB"
        for item in components["memory"]["evidence"]
    )
    assert any(
        item["column"] == "GPU Memory GB"
        for item in components["gpu_memory"]["evidence"]
    )
    sensor_ids = {
        item["source_column"]: item["sensor_id"]
        for item in profile["recognized_sensors"]
    }
    assert {
        "CPU Temperature C": "cpu_temperature",
        "GPU Temperature C": "gpu_temperature",
        "Memory Temperature C": "memory_temperature",
        "Storage Temperature C": "storage_temperature",
    }.items() <= sensor_ids.items()

    firmware = _analyzer(result, "firmware")
    assert firmware["metrics"]["bios_version"]["numeric_count"] == 0
    assert firmware["metrics"]["bios_version"]["mean"] is None
    assert firmware["metrics"]["smbios_version"]["numeric_count"] == 0
    assert firmware["metrics"]["smbios_version"]["mean"] is None
    assert firmware["metrics"]["smbios_version"]["observations"][0][
        "raw_value"
    ] == "3.6"

    thermal = _analyzer(result, "thermal")
    assert {
        "cpu_temperature",
        "gpu_temperature",
        "memory_temperature",
        "storage_temperature",
    } <= set(thermal["metrics"])
    assert "power_thermal.temperature" not in thermal["metrics"]
    for metric_name in (
        "cpu_temperature",
        "gpu_temperature",
        "memory_temperature",
        "storage_temperature",
    ):
        observation = thermal["metrics"][metric_name]["observations"][0]
        assert observation["device_id"] == "HW-001"
        assert observation["source_column"]
        assert observation["unit"] == "Cel"
        assert observation["raw_value"] is not None

    diagnostic = _analyzer(result, "diagnostic")
    warning = next(
        item
        for item in diagnostic["findings"]
        if item.get("type") == "device_health_status"
    )
    assert warning["severity"] == "warning"
    assert warning["device_id"] == "HW-002"
    assert warning["source_column"] == "Health Status"
    assert warning["raw_value"] == "Warning"
    assert warning["status"] == "requires_review"
    assert "not a diagnosis" in warning["message"]

    standards = detect_hardware_standards(dataframe)
    assert "SAS" not in standards["detected_ids"]


def test_hardware_topic_cpu_count_uses_populated_cpu_model_columns():
    result = analyze_hardware_dataframe(
        _hardware_inventory_dataframe()
    )

    assert result["domain_analyses"]["cpu"]["metrics"]["matched_records"][
        "value"
    ] == 2
    assert result["evidence"]
    assert result["evidence_traceability"]["reference_count"] == len(
        result["evidence"]
    )


def test_five_cpu_inventory_rows_count_as_five_records():
    result = analyze_hardware_dataframe(pd.DataFrame({
        "Device ID": [f"HW-{index:03d}" for index in range(1, 6)],
        "CPU Model": [
            "Xeon W5-2455X",
            "Xeon W3-2435",
            "Core i9-14900K",
            "Xeon Gold 6430",
            "Ryzen 9 7900",
        ],
    }))

    assert result["domain_analyses"]["cpu"]["metrics"]["matched_records"][
        "value"
    ] == 5
    assert result["evidence_traceability"]["status"] == "available"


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


def test_inventory_aliases_keep_statuses_storage_health_and_sensor_identity():
    dataframe = pd.DataFrame({
        "Device ID": ["HW-001", "HW-002"],
        "Device Name": ["node-a", "node-b"],
        "CPU Manufacturer": ["Intel", "AMD"],
        "CPU Socket": ["LGA4677", "SP5"],
        "CPU Base GHz": [2.1, 2.4],
        "CPU Max Clock MHz": [4100, 3900],
        "CPU TDP W": [250, 280],
        "GPU Manufacturer": ["NVIDIA", "AMD"],
        "GPU VRAM GB": [48, 64],
        "RAM Capacity GB": [512, 768],
        "RAM ECC": ["Yes", "Yes"],
        "Storage Type": ["NVMe", "NVMe"],
        "Capacity GB": [3840, 7680],
        "SMART Health Percent": [84, 92],
        "BIOS Release Date": ["2026-08-12", "2026-07-20"],
        "UEFI Enabled": [True, True],
        "Firmware Status": ["Warning", "Update Available"],
        "NVMe Critical Warning": [1, 0],
        "Disk Temperature C": [63, 55],
        "Fan Speed RPM": [1200, 1100],
    })
    profile = profile_hardware_dataframe(dataframe)
    expected_mappings = {
        "CPU Manufacturer": "attributes.cpu.cpuid.vendor",
        "CPU Socket": "attributes.cpu.socket",
        "CPU Base GHz": "attributes.cpu.base_frequency",
        "CPU Max Clock MHz": "attributes.cpu.boost_frequency",
        "CPU TDP W": "attributes.cpu.tdp",
        "GPU Manufacturer": "attributes.gpu.vendor",
        "GPU VRAM GB": "attributes.memory.vram_capacity",
        "RAM Capacity GB": "attributes.memory.system_capacity",
        "RAM ECC": "attributes.memory.ecc",
        "Storage Type": "attributes.storage.type",
        "Capacity GB": "attributes.storage_capacity",
        "SMART Health Percent": "attributes.storage.health_percent",
        "BIOS Release Date": "attributes.firmware.release_date",
        "UEFI Enabled": "attributes.firmware.uefi_enabled",
        "Firmware Status": "attributes.firmware.status",
        "NVMe Critical Warning": "attributes.nvme.critical_warning",
    }
    for column, target in expected_mappings.items():
        assert profile["column_mapping"][column] == target
    assert profile["unknown_fields"] == []
    components = {
        item["id"]: item
        for item in profile["taxonomy"]["detected_components"]
    }
    assert not any(
        item["column"] == "GPU VRAM GB"
        for item in components["memory"]["evidence"]
    )
    assert any(
        item["column"] == "GPU VRAM GB"
        for item in components["gpu_memory"]["evidence"]
    )

    sensor_ids = {
        item["source_column"]: item["sensor_id"]
        for item in profile["recognized_sensors"]
    }
    assert sensor_ids["Disk Temperature C"] == "storage_temperature"
    assert sensor_ids["Fan Speed RPM"] == "fan_speed"

    result = analyze_specialized_hardware(
        dataframe,
        hardware_profile=profile,
    )
    storage = _analyzer(result, "storage")
    assert storage["metrics"]["storage.health_percent"]["unit"] == "%"
    assert storage["metrics"]["storage.health_percent"]["numeric_count"] == 2
    assert storage["metrics"]["storage.health_percent"]["mean"] is None
    assert storage["metrics"]["storage.health_percent"][
        "numeric_aggregation_status"
    ] == "not_aggregated_across_devices"
    assert "storage.health_status" not in storage["metrics"]
    warning_metric = storage["metrics"]["nvme.critical_warning"]
    assert warning_metric["numeric_count"] == 0
    assert warning_metric["mean"] is None
    assert warning_metric["numeric_aggregation_status"] == "not_applicable_bitfield"
    assert any(
        item["id"] == "nvme_critical_warning_reported"
        for item in storage["findings"]
    )

    diagnostic = _analyzer(result, "diagnostic")
    warning = next(
        item
        for item in diagnostic["findings"]
        if item.get("type") == "device_health_status"
    )
    assert warning["device_id"] == "HW-001"
    assert warning["raw_value"] == "Warning"

    firmware = _analyzer(result, "firmware")
    assert any(
        item["id"] == "firmware_update_available"
        for item in firmware["findings"]
    )
    thermal = _analyzer(result, "thermal")
    assert thermal["metrics"]["storage_temperature"]["observation_count"] == 2


def test_cpu_thread_warning_compares_counts_within_each_device_row():
    result = analyze_specialized_hardware(
        pd.DataFrame({
            "Device ID": ["HW-001", "HW-002"],
            "CPU Model": ["CPU A", "CPU B"],
            "CPU Cores": [32, 12],
            "CPU Threads": [24, 24],
        })
    )
    findings = _analyzer(result, "cpu")["findings"]
    warning = next(
        item
        for item in findings
        if item["id"] == "cpu_threads_below_cores"
    )
    assert warning["device_id"] == "HW-001"
    assert {item["source_column"] for item in warning["evidence"]} == {
        "CPU Cores",
        "CPU Threads",
    }


def test_power_limit_comparison_normalizes_compatible_explicit_units():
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

    converted_finding = next(
        item
        for item in _analyzer(mismatched, "power")["findings"]
        if item["id"] == "power_limit_exceeded"
    )
    normalized_values = {
        item["attribute"]: item["normalized_value"]
        for item in converted_finding["evidence"]
    }
    assert normalized_values == {
        "power_thermal.output_power": 900.0,
        "power_thermal.power_limit": 750.0,
    }
    assert any(
        item["id"] == "power_limit_exceeded"
        for item in _analyzer(matching, "power")["findings"]
    )


def test_temperature_checks_normalize_mixed_units_and_preserve_raw_values():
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

    assert summary["numeric_aggregation_status"] == "comparable"
    assert summary["maximum"] == 90
    fahrenheit_observation = summary["observations"][1]
    assert fahrenheit_observation["raw_value"] == 105
    assert fahrenheit_observation["normalized_unit"] == "Cel"
    assert fahrenheit_observation["normalized_value"] == 40.55555555555556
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
