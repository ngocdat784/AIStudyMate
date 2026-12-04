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
from app.services.specialized_hardware_analyzers import (
    analyze_specialized_hardware,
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
