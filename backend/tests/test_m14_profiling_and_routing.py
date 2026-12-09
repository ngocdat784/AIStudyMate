from __future__ import annotations

from io import BytesIO

from openpyxl import Workbook
import pandas as pd
import pytest

from app.services.analysis_capabilities.analyzer_contract import AnalyzerContract
from app.services.analysis_capabilities.capability_registry import CapabilityRegistry
from app.services.analysis_capabilities.analyzer_validator import assess_analyzer
from app.services.analysis_router import route_analysis
from app.services.file_profiling import profile_file
from app.services.hardware_workbook_analysis import analyze_hardware_workbook
from app.services.specialized_hardware_analyzers import (
    analyze_specialized_hardware,
)
from app.services.telemetry_interoperability import (
    normalize_telemetry_frames,
    validate_telemetry_records,
)


def _csv_content(text: str) -> bytes:
    return text.encode("utf-8-sig")


def test_profile_file_preserves_version_semantics_and_table_quality() -> None:
    content = _csv_content(
        "Device ID,BIOS Version,SMBIOS Version,CPU Temperature C,Observed At\n"
        "HW-01,1.12,3.7,86,2026-12-04T09:30:00+07:00\n"
        "HW-02,1.13,3.8,82,2026-12-04T09:31:00+07:00\n"
        "HW-02,1.13,3.8,82,2026-12-04T09:31:00+07:00\n"
    )

    profile = profile_file("inventory.csv", content)

    assert profile["structure"]["row_count"] == 3
    assert profile["structure"]["column_count"] == 5
    assert profile["quality"]["duplicate_rows"] == 1
    assert profile["temporal"]["timestamp_columns"] == ["Observed At"]
    assert profile["temporal"]["timezone_status"] == "explicit"
    assert profile["classification"]["data_types"] == [
        "inventory",
        "snapshot",
        "time_series",
    ]
    inferred_types = {
        column["name"]: column["inferred_type"]
        for column in profile["structure"]["tables"][0]["columns"]
    }
    assert inferred_types["BIOS Version"] == "version"
    assert inferred_types["SMBIOS Version"] == "version"
    assert profile["preservation"]["original_headers_preserved"] is True


def test_event_telemetry_csv_profiles_and_routes_with_source_evidence() -> None:
    content = _csv_content(
        "event_id,device_id,event_timestamp,event_type,metric_name,"
        "metric_value,metric_unit,severity\n"
        "EVT-001,CPU-01,2026-12-04T09:30:00Z,measurement,"
        "cpu_temperature,86,C,warning\n"
        "EVT-002,CPU-01,2026-12-04T09:31:00Z,measurement,"
        "fan_speed_rpm,2100,rpm,info\n"
        "EVT-003,CPU-01,2026-12-04T09:32:00Z,note,"
        "note_code,CABLE_CHECK,,info\n"
        "EVT-004,,NOT_A_TIMESTAMP,measurement,"
        "gpu_temperature,72,C,warning\n"
    )

    profile = profile_file("events.csv", content)
    routing = route_analysis(profile)
    dataframe = pd.read_csv(BytesIO(content))
    analysis = analyze_specialized_hardware(
        dataframe,
        selected_analyzer_ids=set(routing["selected_analyzer_ids"]),
    )

    assert profile["classification"]["data_types"] == [
        "event",
        "telemetry",
        "time_series",
    ]
    assert profile["temporal"]["timestamp_columns"] == ["event_timestamp"]
    assert profile["temporal"]["timestamped_observation_count"] == 3
    assert profile["temporal"]["invalid_timestamp_count"] == 1
    quality = profile["hardware_profile"]["data_quality"]
    gpu_sensor = next(
        item
        for item in profile["hardware_profile"]["recognized_sensors"]
        if item["sensor_id"] == "gpu_temperature"
    )
    assert gpu_sensor["domains"] == ["gpu_graphics", "power_thermal"]
    assert quality["uniqueness"]["duplicate_count"] == 0
    assert quality["temporal_integrity"]["timestamp_column"] == "event_timestamp"
    assert any(
        evidence["source_row"] == 5
        and evidence["record_id"] == "EVT-004"
        for finding in quality["completeness"]["findings"]
        for evidence in finding.get("evidence", [])
    )
    metric_unit_field = next(
        field
        for field in quality["completeness"]["fields"]
        if field["source_column"] == "metric_unit"
    )
    assert metric_unit_field["value_states"]["not_applicable"] == 1
    assert set(routing["selected_analyzer_ids"]) == {"cpu", "gpu", "thermal"}
    assert analysis["execution"]["status"] == "completed"

    duplicate_content = content.replace(
        b"EVT-004,,NOT_A_TIMESTAMP",
        b"EVT-001,,NOT_A_TIMESTAMP",
    )
    duplicate_profile = profile_file("events.csv", duplicate_content)
    assert duplicate_profile["quality"]["duplicate_rows"] == 1
    assert (
        duplicate_profile["hardware_profile"]["data_quality"]["uniqueness"][
            "duplicate_count"
        ]
        == 1
    )

    frame = pd.read_csv(BytesIO(content))
    telemetry_records = normalize_telemetry_frames(
        [frame],
        [],
        filename="events.csv",
    )
    telemetry_by_name = {
        record["metric_name_raw"]: record
        for record in telemetry_records
    }
    assert telemetry_by_name["cpu_temperature"]["canonical_metric"] == "cpu.temperature"
    assert telemetry_by_name["fan_speed_rpm"]["canonical_metric"] == "fan.speed"
    assert telemetry_by_name["cpu_temperature"]["timestamp_raw"] == (
        "2026-12-04T09:30:00Z"
    )
    assert telemetry_by_name["cpu_temperature"]["attributes"][
        "telemetry.event_id"
    ] == "EVT-001"
    assert validate_telemetry_records(telemetry_records)["status"] == "valid"


def test_memory_clock_sensor_routes_to_memory_analyzer() -> None:
    content = _csv_content(
        "event_id,event_timestamp,metric_name,metric_value,metric_unit,device\n"
        "EVT-MEM-001,2026-12-04T09:30:00Z,Memory Clock,2800,MHz,DDR5\n"
    )

    profile = profile_file("memory-events.csv", content)
    routing = route_analysis(profile)
    frame = pd.read_csv(BytesIO(content))
    analysis = analyze_specialized_hardware(
        frame,
        hardware_profile=profile["hardware_profile"],
        selected_analyzer_ids=set(routing["selected_analyzer_ids"]),
    )

    assert "memory" in routing["selected_analyzer_ids"]
    memory_decision = next(
        item
        for item in routing["decisions"]
        if item["analyzer_id"] == "memory"
    )
    assert "memory.frequency" in memory_decision["matched_fields"]
    assert "memory.frequency" in memory_decision["explanation"]
    memory_analyzer = next(
        item for item in analysis["analyzers"]
        if item["analyzer_id"] == "memory"
    )
    assert memory_analyzer["status"] == "completed"
    assert any(
        item["attribute"] == "memory.frequency"
        and item["raw_value"] == 2800
        and item["unit_raw"] == "MHz"
        for item in memory_analyzer["evidence"]
    )
    assert any(
        "does not by itself establish sustained stability" in limitation
        for limitation in memory_analyzer["limitations"]
    )
    assert "memory" in analysis["analysis_routing"]["selected_analyzer_ids"]


def test_memory_usage_and_storage_health_route_with_source_evidence() -> None:
    content = _csv_content(
        "Record ID;Sensor;Value;Unit;Device;Timestamp\n"
        "HW-MEM-001;Memory Usage;115;%;DDR5 32 GB;2026-12-08T10:00:00\n"
        "HW-GPU-001;GPU Power;175;W;NVIDIA RTX 4070;2026-12-08T10:01:00\n"
        "HW-STO-001;Storage Health;-5;%;Samsung NVMe SSD;NOT_A_TIMESTAMP\n"
    )

    profile = profile_file("edge-cases.csv", content)
    routing = route_analysis(profile)
    frame = pd.read_csv(BytesIO(content), sep=";")
    analysis = analyze_specialized_hardware(
        frame,
        hardware_profile=profile["hardware_profile"],
        selected_analyzer_ids=set(routing["selected_analyzer_ids"]),
    )

    sensors = {
        item["sensor_id"]: item
        for item in profile["hardware_profile"]["recognized_sensors"]
    }
    assert sensors["memory_usage"]["domains"] == ["memory", "monitoring"]
    assert sensors["storage_health_percent"]["domains"] == ["storage"]
    assert sensors["gpu_power_draw"]["domains"] == [
        "gpu_graphics",
        "power_thermal",
    ]
    assert {"memory", "storage"} <= set(routing["selected_analyzer_ids"])
    assert profile["temporal"]["invalid_timestamp_count"] == 1
    normalization_by_row = {
        item["source_row"]: item
        for item in profile["hardware_profile"]["measurement_normalizations"]
    }
    assert normalization_by_row[2]["source_record_id"] == "HW-MEM-001"
    assert normalization_by_row[2]["sensor_raw"] == "Memory Usage"
    assert normalization_by_row[2]["device_label"] == "DDR5 32 GB"
    assert normalization_by_row[3]["sensor_raw"] == "GPU Power"

    analyzers = {
        item["analyzer_id"]: item for item in analysis["analyzers"]
    }
    memory_finding = next(
        item
        for item in analyzers["memory"]["anomalies"]
        if item["rule_id"] == "memory_usage_bounds"
    )
    storage_finding = next(
        item
        for item in analyzers["storage"]["anomalies"]
        if item["rule_id"] == "storage_health_percent_bounds"
    )
    assert memory_finding["evidence"][0]["raw_value"] == 115
    assert memory_finding["evidence"][0]["source_row"] == 2
    assert storage_finding["evidence"][0]["raw_value"] == -5
    assert storage_finding["evidence"][0]["source_row"] == 4
    assert any(
        item["attribute"] == "gpu.power_draw"
        and item["raw_value"] == 175
        for item in analyzers["gpu"]["evidence"]
    )


def test_xlsx_profile_counts_source_columns_and_empty_sheets() -> None:
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Inventory"
    worksheet.append(["Device ID", "CPU Model"])
    worksheet.append(["HW-01", "Xeon"])
    workbook.create_sheet("Empty")
    output = BytesIO()
    workbook.save(output)

    profile = profile_file("inventory.xlsx", output.getvalue())

    assert profile["structure"]["sheet_count"] == 2
    assert profile["structure"]["row_count"] == 1
    assert profile["structure"]["column_count"] == 2
    assert profile["structure"]["tables"][0]["headers"] == [
        "Device ID",
        "CPU Model",
    ]
    assert profile["structure"]["tables"][0]["source_sheet"] == "Inventory"
    assert profile["structure"]["empty_sheets"] == ["Empty"]
    assert profile["sheet_profiles"][0]["source_sheet"] == "Inventory"
    assert profile["sheet_profiles"][1]["status"] == "empty"
    assert "hardware" in profile["sheet_profiles"][0]["domains"]
    assert profile["sheet_profiles"][1]["domains"] == []


def test_xlsx_with_only_empty_sheets_profiles_as_empty() -> None:
    workbook = Workbook()
    workbook.active.title = "Blank"
    output = BytesIO()
    workbook.save(output)

    profile = profile_file("empty.xlsx", output.getvalue())

    assert profile["structure"]["sheet_count"] == 1
    assert profile["structure"]["row_count"] == 0
    assert profile["structure"]["empty_sheets"] == ["Blank"]
    assert profile["sheet_profiles"][0]["status"] == "empty"


def test_multidomain_workbook_profiles_each_sheet_with_contextual_fields() -> None:
    workbook = Workbook()
    workbook.active.title = "README"
    workbook.active.append(["Description", "Notes"])
    workbook.active.append(["Test workbook", "Multi-domain"])
    sheets = {
        "Hardware_Inventory": [
            ["device_id", "system_ram_gb", "inventory_date"],
            ["HW-01", 64, "2026-12-01"],
        ],
        "CPU_Benchmark": [
            ["device_id", "workload", "benchmark_score", "benchmark_version"],
            ["CPU-01", "render", 1200, "1.0"],
        ],
        "GPU_Telemetry": [
            [
                "device_id",
                "timestamp",
                "gpu_temperature_C",
                "hotspot_temperature_C",
                "gpu_clock_MHz",
                "gpu_utilization_percent",
            ],
            ["GPU-01", "2026-12-01T09:00:00Z", 68, 75, 1800, 80],
        ],
        "Storage_Health": [
            ["device_id", "temperature_C", "power_on_hours", "observed_at"],
            ["SSD-01", 40, 1000, "2026-12-01T09:00:00Z"],
        ],
        "Production_Daily": [
            ["plant_id", "line_id", "production_date", "target_units", "actual_units"],
            ["P-01", "L-01", "2026-12-01", 100, 95],
        ],
        "Quality_Inspection": [
            ["inspection_id", "line_id", "inspection_date", "defect_type", "defect_count"],
            ["Q-01", "L-01", "2026-12-01", "scratch", 2],
        ],
    }
    for name, rows in sheets.items():
        worksheet = workbook.create_sheet(name)
        for row in rows:
            worksheet.append(row)
    output = BytesIO()
    workbook.save(output)

    profile = profile_file("multidomain.xlsx", output.getvalue())

    profiles = {
        sheet["source_sheet"]: sheet
        for sheet in profile["sheet_profiles"]
    }
    assert "production" in profiles["Production_Daily"]["domains"]
    assert "quality" in profiles["Quality_Inspection"]["domains"]
    assert "production" not in profiles["Quality_Inspection"]["domains"]
    assert "time_series" in profiles["Production_Daily"]["data_types"]
    assert "time_series" not in profiles["Quality_Inspection"]["data_types"]
    assert profiles["Hardware_Inventory"]["column_mapping"]["system_ram_gb"] == "system_memory"
    assert profiles["Hardware_Inventory"]["unknown_fields"] == []
    assert profiles["Hardware_Inventory"]["temporal"]["has_timestamp"] is False
    assert profiles["Production_Daily"]["temporal"]["timestamp_columns"] == [
        "production_date",
    ]
    production_route = route_analysis(
        profile,
        custom_prompt="Analyze production output",
    )
    quality_route = route_analysis(
        profile,
        custom_prompt="Analyze quality inspections",
    )
    assert production_route["selected_analyzer_ids"] == ["production"]
    assert quality_route["selected_analyzer_ids"] == ["quality"]

    gpu = profiles["GPU_Telemetry"]
    assert gpu["column_mapping"]["hotspot_temperature_C"] == "gpu_hotspot_temperature"
    assert gpu["column_mapping"]["gpu_clock_MHz"] == "gpu_clock"
    assert {
        item["sensor_id"] for item in gpu["recognized_sensors"]
    } >= {"gpu_hotspot_temperature", "gpu_clock", "gpu_utilization"}

    storage = profiles["Storage_Health"]
    assert storage["column_mapping"]["temperature_C"] == "storage_temperature"
    assert storage["column_mapping"]["power_on_hours"] == "storage.power_on_hours"
    assert {
        (item["column"], item["normalized_unit"])
        for item in storage["unit_profile"]
    } >= {("temperature_C", "Cel"), ("power_on_hours", "h")}
    assert all(
        item["sensor_id"] != "power"
        for item in storage["recognized_sensors"]
    )

    analysis = analyze_hardware_workbook(
        "multidomain.xlsx",
        output.getvalue(),
        file_profile=profile,
    )
    assert analysis is not None
    assert analysis["analysis_type"] == "multi_domain_workbook"
    assert analysis["dataset_classification"]["analyses"]["production"]["ready"]
    assert analysis["dataset_classification"]["analyses"]["quality"]["ready"]
    assert analysis["unknown_fields"]["by_sheet"] == {}
    assert "inventory_date" not in analysis["unknown_fields"]["by_sheet"].get(
        "Hardware_Inventory",
        [],
    )
    workbook_profiles = {
        item["source_sheet"]: item
        for item in analysis["hardware_workbook_analysis"]["sheet_profiles"]
    }
    assert workbook_profiles["Storage_Health"]["column_mapping"][
        "temperature_C"
    ] == "attributes.storage_temperature"
    assert workbook_profiles["GPU_Telemetry"]["column_mapping"][
        "hotspot_temperature_C"
    ] == "attributes.gpu.hotspot_temperature"
    routes = {
        item["source_sheet"]: set(item["selected_analyzer_ids"])
        for item in analysis["sheet_analysis_routing"]
    }
    assert routes["Production_Daily"] == {"production"}
    assert routes["Quality_Inspection"] == {"quality"}
    assert "production" not in routes["Hardware_Inventory"]
    assert "performance" in routes["CPU_Benchmark"]
    assert {"gpu", "thermal", "performance"} <= routes["GPU_Telemetry"]
    assert {
        item["source_sheet"]: item["status"]
        for item in analysis["production_intelligence_by_sheet"]
    } == {"Production_Daily": "completed"}
    assert {
        item["source_sheet"]: item["status"]
        for item in analysis["quality_intelligence_by_sheet"]
    } == {"Quality_Inspection": "completed"}
    quality_requested = analyze_hardware_workbook(
        "multidomain.xlsx",
        output.getvalue(),
        file_profile=profile,
        analysis_routing=route_analysis(
            profile,
            custom_prompt="Analyze quality inspections",
        ),
    )
    assert quality_requested is not None
    requested_routes = {
        item["source_sheet"]: set(item["selected_analyzer_ids"])
        for item in quality_requested["sheet_analysis_routing"]
    }
    assert requested_routes["Quality_Inspection"] == {"quality"}
    assert requested_routes["Production_Daily"] == set()
    assert quality_requested["production_intelligence_by_sheet"] == []
    assert {
        item["source_sheet"]: item["status"]
        for item in quality_requested["quality_intelligence_by_sheet"]
    } == {"Quality_Inspection": "completed"}


def test_prompt_routes_only_requested_applicable_analyzers() -> None:
    content = _csv_content(
        "Device ID,GPU Model,GPU Temperature C\n"
        "HW-01,NVIDIA RTX 4000,68\n"
    )
    profile = profile_file("systems.csv", content)

    routing = route_analysis(profile, custom_prompt="Phân tích nhiệt độ GPU")

    assert set(routing["prompt_intents"]) == {"gpu", "thermal"}
    assert set(routing["selected_analyzer_ids"]) == {"gpu", "thermal"}
    assert routing["ai_used_for_routing"] is False


def test_profile_file_rejects_empty_upload() -> None:
    with pytest.raises(ValueError, match="File tải lên đang trống"):
        profile_file("empty.csv", b"")


def test_whitespace_only_file_is_invalid_not_classified_as_static() -> None:
    profile = profile_file("blank.csv", b"  \n")

    assert profile["quality"]["status"] == "invalid"
    assert profile["classification"]["data_types"] == ["unknown"]


def test_requested_analyzer_without_matching_fields_is_insufficient() -> None:
    profile = profile_file(
        "gpu.csv",
        _csv_content("GPU Model,GPU Memory GB\nRTX 4000,16\n"),
    )

    routing = route_analysis(profile, custom_prompt="Phân tích CPU")

    decisions = {
        item["analyzer_id"]: item
        for item in routing["decisions"]
    }
    assert decisions["cpu"]["status"] == "insufficient_data"
    assert "cpu" not in routing["selected_analyzer_ids"]


def test_prompt_negation_does_not_select_excluded_analyzer() -> None:
    profile = profile_file(
        "systems.csv",
        _csv_content(
            "CPU Model,GPU Model,GPU Temperature C\n"
            "Example CPU,RTX 4000,68\n"
        ),
    )

    routing = route_analysis(
        profile,
        custom_prompt="Chỉ phân tích GPU, không phân tích CPU",
    )

    assert set(routing["selected_analyzer_ids"]) == {"gpu"}


def test_specialized_execution_obeys_router_selection() -> None:
    dataframe = pd.DataFrame({
        "GPU Model": ["RTX 4000"],
        "GPU Temperature C": [68],
    })
    profile = profile_file(
        "systems.csv",
        _csv_content(
            "GPU Model,GPU Temperature C\nRTX 4000,68\n"
        ),
    )
    routing = route_analysis(profile, custom_prompt="GPU thermal")

    analysis = analyze_specialized_hardware(
        dataframe,
        selected_analyzer_ids=set(routing["selected_analyzer_ids"]),
    )

    assert {item["analyzer_id"] for item in analysis["analyzers"]} == {
        "gpu",
        "thermal",
    }
    assert analysis["execution"]["status"] == "completed"
    assert {
        node["node_id"]
        for node in analysis["execution"]["nodes"]
    } == {"gpu", "thermal"}


def test_registry_rejects_duplicate_analyzer_ids() -> None:
    registry = CapabilityRegistry()
    contract = AnalyzerContract(
        analyzer_id="example",
        domain="hardware",
        output_schema={
            "type": "object",
            "$id": "https://example.test/output.json",
        },
        version="1.0.0",
    )
    registry.register(contract)

    with pytest.raises(ValueError, match="Duplicate analyzer ID"):
        registry.register(contract)


def test_registry_blocks_unmet_dependencies() -> None:
    profile = profile_file(
        "cpu.csv",
        _csv_content("CPU Model\nExample CPU\n"),
    )
    contract = AnalyzerContract(
        analyzer_id="cpu_temporal",
        domain="hardware",
        optional_fields=("cpu_model",),
        dependencies=("timestamps",),
        output_schema={
            "type": "object",
            "$id": "https://example.test/temporal.json",
        },
        version="1.0.0",
    )

    decision = assess_analyzer(
        contract,
        profile,
        explicitly_requested=True,
    )

    assert decision["status"] == "blocked"
    assert decision["missing_dependencies"] == ["timestamps"]
