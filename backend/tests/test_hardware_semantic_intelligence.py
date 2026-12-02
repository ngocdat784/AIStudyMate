import pandas as pd

from app.services.hardware_knowledge_base import profile_hardware_dataframe


def test_contextual_sensor_semantics_map_attributes_without_collapsing_meaning():
    dataframe = pd.DataFrame({
        "Sensor": [
            "Core VID",
            "CPU Package Temp",
            "GPU Core Clock",
            "GPU Memory Clock",
            "RAM Speed",
            "RAM Speed",
            "SSD Life Remaining",
            "SSD Percentage Used",
        ],
        "Value": [1.2, 82, 2100, 1200, 6400, 3200, 91, 9],
        "Unit": ["V", "deg C", "MHz", "MHz", "MT/s", "MHz", "%", "%"],
        "Device": [
            "Intel Core i7-13700K",
            "Intel Core i7-13700K",
            "NVIDIA RTX 4070",
            "NVIDIA RTX 4070",
            "DDR5 DIMM",
            "DDR5 DIMM",
            "NVMe SSD",
            "NVMe SSD",
        ],
        "CPU Architecture": ["x86-64"] * 8,
        "GPU Architecture": ["Ada"] * 8,
    })

    profile = profile_hardware_dataframe(dataframe)
    mappings = {
        item["source_value"]: item["target_attribute"]
        for item in profile["semantic_mappings"]
    }

    assert mappings == {
        "Core VID": "cpu.core_voltage_reported",
        "CPU Package Temp": "cpu.package_temperature",
        "GPU Core Clock": "gpu.clock",
        "GPU Memory Clock": "gpu.memory_clock",
        "RAM Speed": "memory.frequency",
        "SSD Life Remaining": "storage.life_remaining_percent",
        "SSD Percentage Used": "storage.percentage_used",
    }
    core_vid = next(
        item
        for item in profile["semantic_mappings"]
        if item["source_value"] == "Core VID"
    )
    assert core_vid["unit_dimension"] == "voltage"
    assert "Intel Core i7-13700K" in core_vid["evidence"]["context"]

    taxonomy = profile["taxonomy"]
    components = {item["id"]: item for item in taxonomy["detected_components"]}
    assert components["cpu"]["vendors"] == ["intel"]
    assert components["cpu"]["architectures"] == ["x86_64"]
    assert components["gpu"]["vendors"] == ["nvidia"]
    assert components["gpu"]["architectures"] == ["ada"]
    assert "DDR5" in components["memory"]["technologies"]

    assert len(profile["semantic_relationships"]) == len(dataframe)
    assert all(
        item["relation"] == "measures"
        and item["status"] == "observed"
        and item["evidence"]["columns"] == ["Sensor", "Device"]
        for item in profile["semantic_relationships"]
    )
    assert all(
        item["observed"] is False
        for item in taxonomy["relationship_candidates"]
    )


def test_core_vid_requires_voltage_unit_and_cpu_device_context():
    contextual_mapping = profile_hardware_dataframe(pd.DataFrame({
        "Core VID": [1.2],
        "Unit": ["V"],
        "Device": ["Intel Core i7-13700K"],
    }))
    no_device_context = profile_hardware_dataframe(pd.DataFrame({
        "Core VID": [1.2],
        "Unit": ["V"],
        "Device": ["Unknown controller"],
    }))
    wrong_unit = profile_hardware_dataframe(pd.DataFrame({
        "Core VID": [1.2],
        "Unit": ["deg C"],
        "Device": ["Intel Core i7-13700K"],
    }))
    missing_unit = profile_hardware_dataframe(pd.DataFrame({
        "Core VID": [1.2],
        "Device": ["Intel Core i7-13700K"],
    }))

    assert contextual_mapping["column_mapping"]["Core VID"] == (
        "attributes.cpu.core_voltage_reported"
    )
    assert contextual_mapping["semantic_mappings"][0]["target_attribute"] == (
        "cpu.core_voltage_reported"
    )
    assert "Core VID" not in no_device_context["column_mapping"]
    assert "Core VID" not in wrong_unit["column_mapping"]
    assert "Core VID" not in missing_unit["column_mapping"]
    assert no_device_context["semantic_mappings"] == []
    assert wrong_unit["semantic_mappings"] == []
    assert missing_unit["semantic_mappings"] == []


def test_taxonomy_does_not_infer_processor_architecture_from_model_brand():
    profile = profile_hardware_dataframe(pd.DataFrame({
        "Device": [
            "Intel Core i7-13700K",
            "NVIDIA RTX 4070",
            "DDR5 DIMM",
        ],
    }))

    components = {
        item["id"]: item
        for item in profile["taxonomy"]["detected_components"]
    }
    assert components["cpu"]["vendors"] == ["intel"]
    assert components["gpu"]["vendors"] == ["nvidia"]
    assert components["memory"]["technologies"] == ["DDR5"]
    assert components["cpu"]["architectures"] == []


def test_ram_speed_uses_unit_dimension_to_distinguish_rate_from_clock():
    profile = profile_hardware_dataframe(pd.DataFrame({
        "Sensor": ["RAM Speed", "RAM Speed"],
        "Value": [6400, 3200],
        "Unit": ["MT/s", "MHz"],
        "Device": ["DDR5", "DDR5"],
    }))

    mappings = {
        item["unit_dimension"]: item["target_attribute"]
        for item in profile["semantic_mappings"]
    }
    assert mappings == {
        "data_rate": "memory.data_rate",
        "frequency": "memory.frequency",
    }

