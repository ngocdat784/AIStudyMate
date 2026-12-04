from io import BytesIO
from pathlib import Path

import pandas as pd
from openpyxl import Workbook

from app.services.cross_domain_hardware_intelligence import (
    analyze_cross_domain_hardware,
)
from app.services.hardware_knowledge_base import profile_hardware_dataframe
from app.services.hardware_service import analyze_hardware_dataframe
from app.services.hardware_workbook_analysis import analyze_hardware_workbook
from app.services.specialized_hardware_analyzers import (
    analyze_specialized_hardware,
)


def _source(frame: pd.DataFrame, source_id: str = "hardware.csv") -> dict:
    frame.attrs["source_filename"] = source_id
    profile = profile_hardware_dataframe(frame)
    return {
        "source_id": source_id,
        "dataframe": frame,
        "hardware_profile": profile,
        "specialized_hardware_analysis": analyze_specialized_hardware(
            frame,
            hardware_profile=profile,
        ),
    }


def _module(result: dict, module_name: str) -> dict:
    return result["modules"][module_name]


def test_tagged_hardware_csv_combines_domains_and_keeps_document_time_scoped():
    path = (
        Path(__file__).parent.parent
        / "test_data"
        / "phase2_universal_csv_test.csv"
    )
    dataframe = pd.read_csv(
        path,
        sep=";",
        comment="#",
        encoding="utf-8-sig",
    )
    dataframe.attrs["source_filename"] = path.name
    dataframe.attrs["document_metadata_lines"] = [
        "Host=LAB-WS-01;Collected=2026-11-30T10:00:00"
    ]

    result = analyze_hardware_dataframe(dataframe)
    cross_domain = result["cross_domain_hardware_intelligence"]

    assert cross_domain["status"] == "available"
    assert {"cpu", "gpu", "memory", "power_thermal"} <= set(
        cross_domain["observed_domains"]
    )
    assert cross_domain["evidence_count"] >= 6
    assert cross_domain["evidence"]
    assert all(
        item["source_id"] == path.name and item["source_row"] >= 2
        for item in cross_domain["evidence"]
    )
    assert _module(cross_domain, "temporal")["status"] == "insufficient_data"
    assert (
        _module(cross_domain, "temporal")["timestamped_observation_count"]
        == 0
    )
    assert (
        result["telemetry"]["timestamp_scope"] == "document"
    )


def test_workbook_combines_hardware_domains_and_preserves_sheet_evidence():
    workbook = Workbook()
    cpu_sheet = workbook.active
    cpu_sheet.title = "CPU_Telemetry"
    cpu_sheet.append(["Device", "CPU Package Temperature (deg C)"])
    cpu_sheet.append(["Intel Core i7", 82])
    gpu_sheet = workbook.create_sheet("GPU_Telemetry")
    gpu_sheet.append(["Device", "GPU Temperature (deg C)"])
    gpu_sheet.append(["NVIDIA RTX 4070", 73])
    content = BytesIO()
    workbook.save(content)

    result = analyze_hardware_workbook("system-telemetry.xlsx", content.getvalue())
    cross_domain = result["cross_domain_hardware_intelligence"]

    assert {"cpu", "gpu"} <= set(cross_domain["observed_domains"])
    assert {
        item["source_sheet"] for item in cross_domain["evidence"]
    } == {"CPU_Telemetry", "GPU_Telemetry"}
    assert all(
        item["source_id"] == "system-telemetry.xlsx"
        and item["source_row"] == 2
        for item in cross_domain["evidence"]
    )
    graph = _module(cross_domain, "knowledge_graph")
    assert graph["status"] == "available"
    assert graph["node_count"] >= 2


def test_knowledge_graph_only_marks_explicit_sensor_links_as_observed():
    source = _source(pd.DataFrame({
        "Sensor": ["CPU Temperature"],
        "Value": [82],
        "Unit": ["C"],
        "Device": ["CPU-0"],
    }))
    graph = _module(
        analyze_cross_domain_hardware([source]),
        "knowledge_graph",
    )

    assert any(
        edge["relation"] == "monitored_by"
        and edge["status"] == "observed"
        for edge in graph["edges"]
    )


def test_single_snapshot_never_confirms_a_cpu_bottleneck():
    source = _source(pd.DataFrame({
        "CPU Utilization (%)": [98],
        "GPU Utilization (%)": [55],
        "Memory Utilization (%)": [90],
        "FPS": [42],
        "GPU Temperature (deg C)": [65],
    }))
    result = analyze_cross_domain_hardware([source])
    bottleneck = _module(result, "bottleneck")

    assert bottleneck["status"] == "insufficient_data"
    assert bottleneck["conclusion"] == "not_established"
    assert any(
        item["assessment"] == "snapshot_only"
        for item in bottleneck["hypotheses"]
    )
    assert _module(result, "temporal")["status"] == "insufficient_data"


def test_aligned_samples_enable_descriptive_correlation_and_bottleneck_hypothesis():
    source = _source(pd.DataFrame({
        "Timestamp": [
            "2026-12-01T10:00:00Z",
            "2026-12-01T10:00:01Z",
            "2026-12-01T10:00:02Z",
            "2026-12-01T10:00:03Z",
        ],
        "CPU Utilization (%)": [98, 97, 96, 95],
        "GPU Utilization (%)": [60, 55, 50, 45],
        "Memory Utilization (%)": [50, 55, 60, 65],
        "FPS": [120, 110, 100, 90],
    }))
    result = analyze_cross_domain_hardware([source])

    temporal = _module(result, "temporal")
    correlation = _module(result, "correlation")
    bottleneck = _module(result, "bottleneck")
    assert temporal["status"] == "available"
    assert temporal["series_count"] >= 3
    assert correlation["status"] == "available"
    assert all(
        item["paired_point_count"] >= 3
        and "does not establish causation" in item["interpretation"]
        for item in correlation["correlations"]
    )
    assert bottleneck["status"] == "available"
    assert bottleneck["conclusion"] == "candidate_requires_validation"
    assert bottleneck["hypotheses"][0]["assessment"] == "temporal_candidate"


def test_thermal_root_cause_stays_a_hypothesis_with_traceable_samples():
    source = _source(pd.DataFrame({
        "Timestamp": [
            "2026-12-01T10:00:00Z",
            "2026-12-01T10:00:01Z",
            "2026-12-01T10:00:02Z",
        ],
        "CPU Package Temperature (deg C)": [78, 84, 91],
        "CPU Clock (MHz)": [4500, 4200, 3800],
        "Device": ["Intel Core i7"] * 3,
    }))
    result = analyze_cross_domain_hardware([source])
    root_cause = _module(result, "root_cause")
    candidate = next(
        item
        for item in root_cause["hypotheses"]
        if item["id"] == "temperature_rise_with_clock_decline"
    )

    assert candidate["assessment"] == "temporal_candidate"
    assert candidate["evidence_ids"]
    assert root_cause["status"] == "available"
    assert "not root-cause proof" in root_cause["causality_policy"]


def test_cross_domain_reasoning_links_findings_to_same_device_evidence():
    source = _source(pd.DataFrame({
        "Host": ["LAB-01"],
        "Device ID": ["HW-001"],
        "Health Status": ["Warning"],
        "CPU Temperature C": [92],
        "GPU Temperature C": [68],
        "Fan Speed RPM": [900],
    }))
    result = analyze_cross_domain_hardware([source])
    reasoning = _module(result, "reasoning")
    finding = next(
        item
        for item in reasoning["findings"]
        if item["finding_id"] == "device_health_status"
    )
    evidence_by_id = {
        item["evidence_id"]: item
        for item in result["evidence"]
    }

    related = [
        evidence_by_id[evidence_id]
        for evidence_id in finding["related_evidence_ids"]
    ]
    assert finding["evidence_ids"]
    assert finding["related_evidence_basis"].startswith(
        "same explicit device identifier"
    )
    assert {item["domains"][0] for item in related} >= {"cpu", "gpu"}
    recommendation = next(
        item
        for item in reasoning["recommendations"]
        if "device health status" in item["title"]
    )
    assert recommendation["confidence"]["score"] is None


def test_compatibility_engine_requires_explicit_paired_specs_and_units():
    source = _source(pd.DataFrame({
        "CPU Socket": ["LGA 1700"],
        "Motherboard Socket": ["LGA1700"],
        "Memory Type": ["DDR5"],
        "Motherboard Supported Memory": ["DDR4, DDR5"],
        "GPU PCIe Interface": ["PCIe 4.0 x16"],
        "Motherboard PCIe Slots": ["PCIe 5.0 x16"],
        "PSU Capacity (W)": [750],
        "Total System Power Requirement (W)": [800],
        "GPU Power Connector Required": ["2x 8-pin"],
        "PSU Available Connectors": ["1x 8-pin"],
        "Motherboard Form Factor": ["ATX"],
        "Case Supported Form Factor": ["Micro ATX, ATX"],
    }), "system-specs.csv")
    result = analyze_cross_domain_hardware([source])
    checks = {
        item["id"]: item
        for item in _module(result, "compatibility")["checks"]
    }

    assert checks["cpu_motherboard_socket"]["status"] == "compatible"
    assert checks["memory_generation_support"]["status"] == "compatible"
    assert checks["gpu_motherboard_pcie_interface"]["status"] == "needs_review"
    assert checks["psu_declared_system_power"]["status"] == "incompatible"
    assert checks["gpu_psu_connector"]["status"] == "incompatible"
    assert checks["motherboard_case_form_factor"]["status"] == "compatible"
    assert all(check["evidence_ids"] for check in checks.values())
    reasoning = _module(result, "reasoning")
    psu_recommendation = next(
        item
        for item in reasoning["recommendations"]
        if "psu declared system power" in item["title"]
    )
    assert psu_recommendation["confidence"]["score"] is None
    assert psu_recommendation["evidence_ids"]
    assert reasoning["engine_policy"]["correlation_is_causation"] is False
    graph = _module(result, "knowledge_graph")
    assessed_edge = next(
        edge
        for edge in graph["edges"]
        if edge["relation"] == "compatible_with"
        and edge["status"] == "assessed"
    )
    assert assessed_edge["evidence"][0]["evidence_ids"]


def test_cross_file_join_matches_explicit_labels_without_claiming_identity():
    first = _source(
        pd.DataFrame({
            "Sensor": ["GPU Temperature"],
            "Value": [73],
            "Unit": ["deg C"],
            "Device": ["NVIDIA RTX 4070"],
        }),
        "gpu-telemetry.csv",
    )
    second = _source(
        pd.DataFrame({
            "Sensor": ["GPU Memory Used"],
            "Value": [8.4],
            "Unit": ["GiB"],
            "Device": ["NVIDIA RTX 4070"],
        }),
        "gpu-inventory.csv",
    )
    result = analyze_cross_domain_hardware([first, second])
    cross_file = _module(result, "cross_file")

    assert cross_file["status"] == "available"
    assert cross_file["matched_device_count"] == 1
    assert cross_file["links"][0]["source_count"] == 2
    assert cross_file["links"][0]["identity_verified"] is False
