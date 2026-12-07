import json
from pathlib import Path

import pandas as pd


BACKEND_ROOT = Path(__file__).resolve().parents[1]
TEST_DATA = BACKEND_ROOT / "test_data"


def test_hardware_sensor_fixture_has_complete_unique_measurements():
    frame = pd.read_csv(
        TEST_DATA / "phase2_universal_csv_test.csv",
        sep=";",
        skiprows=2,
    )

    assert frame.shape == (6, 4)
    assert frame["Sensor"].nunique() == len(frame)
    assert frame["Device"].nunique() == 4
    assert frame[["Sensor", "Value", "Unit", "Device"]].notna().all().all()
    assert pd.to_numeric(frame["Value"], errors="coerce").notna().all()


def test_material_fixture_covers_lots_suppliers_products_and_units():
    frame = pd.read_csv(TEST_DATA / "material_intelligence_test.csv", sep=";")

    assert frame.shape == (15, 20)
    assert frame["Material Lot"].is_unique
    assert frame["Material"].nunique() == 3
    assert frame["Supplier"].nunique() == 3
    assert frame["Product"].nunique() == 3
    assert frame["Material Unit"].nunique() == 2
    assert frame[["Date", "Material", "Material Lot", "Supplier"]].notna().all().all()
    for column in (
        "Production",
        "Planned Consumption",
        "Actual Consumption",
        "Material Stock",
        "Material Loss",
        "Material Cost",
    ):
        assert pd.to_numeric(frame[column], errors="coerce").ge(0).all()


def test_predictive_fixture_has_chronological_multiline_machine_coverage():
    frame = pd.read_csv(TEST_DATA / "predictive_intelligence_test.csv", sep=";")

    assert frame.shape == (90, 24)
    assert pd.to_datetime(frame["Date"], errors="coerce").notna().all()
    assert frame["Date"].nunique() == 45
    assert frame["Line"].nunique() == 2
    assert frame["Machine"].nunique() == 2
    assert set(frame["Machine_Status"]) == {"Running", "Failure"}
    assert set(frame["Downtime_Type"]) == {"Routine", "Breakdown"}
    assert frame[["Production", "Inspected_Quantity", "Material_Stock"]].notna().all().all()
    assert frame.duplicated().sum() == 0


def test_quality_fixture_preserves_grouped_measurements_and_explicit_nulls():
    frame = pd.read_csv(TEST_DATA / "quality_intelligence_test.csv")

    assert frame.shape == (40, 18)
    assert frame["Subgroup_ID"].nunique() == 20
    assert frame.groupby("Subgroup_ID").size().eq(2).all()
    assert frame["Defect_Type"].notna().sum() == 8
    assert frame["Defect_Type"].isna().sum() == 32
    measurements = pd.to_numeric(frame["Measurement_Value"], errors="coerce")
    lower = pd.to_numeric(frame["Lower_Spec_Limit"], errors="coerce")
    upper = pd.to_numeric(frame["Upper_Spec_Limit"], errors="coerce")
    assert measurements.notna().all()
    assert (measurements >= lower).all()
    assert (measurements <= upper).all()


def test_root_cause_fixture_has_complete_multidimensional_observations():
    frame = pd.read_csv(TEST_DATA / "root_cause_intelligence_test.csv")

    assert frame.shape == (40, 18)
    assert frame.notna().all().all()
    assert frame.duplicated().sum() == 0
    assert frame["Date"].nunique() == 40
    for column, minimum_categories in (
        ("Product", 2),
        ("Line", 2),
        ("Shift", 2),
        ("Machine", 2),
        ("Process", 2),
        ("Operator", 2),
        ("Material", 2),
        ("Material Lot", 4),
        ("Defect Type", 2),
    ):
        assert frame[column].nunique() >= minimum_categories
    assert (
        pd.to_numeric(frame["Defective Units"], errors="coerce")
        <= pd.to_numeric(frame["Inspected Quantity"], errors="coerce")
    ).all()


def test_event_fixture_keeps_documented_duplicate_missing_and_invalid_cases():
    frame = pd.read_csv(TEST_DATA / "m14_multifile_events.csv")
    timestamps = pd.to_datetime(
        frame["event_timestamp"],
        errors="coerce",
        utc=True,
    )

    assert frame.shape == (5, 8)
    assert frame["event_id"].duplicated(keep=False).sum() == 2
    assert frame["device_id"].isna().sum() == 1
    assert timestamps.isna().sum() == 1
    assert frame["event_type"].nunique() >= 3
    assert frame["severity"].nunique() >= 3


def test_ground_truth_case_ids_and_expected_sensors_are_unambiguous():
    benchmark = json.loads(
        (TEST_DATA / "hardware_intelligence_benchmark.json").read_text(
            encoding="utf-8"
        )
    )
    routing = json.loads(
        (
            BACKEND_ROOT.parent
            / "knowledge_base"
            / "evaluations"
            / "analysis_routing_ground_truth.json"
        ).read_text(encoding="utf-8")
    )
    benchmark_case_ids = [case["case_id"] for case in benchmark["cases"]]
    routing_case_ids = [case["case_id"] for case in routing["cases"]]

    assert len(benchmark_case_ids) == len(set(benchmark_case_ids))
    assert len(routing_case_ids) == len(set(routing_case_ids))
    for case in benchmark["cases"]:
        sensors = [sensor["raw_name"] for sensor in case["expected"]["sensors"]]
        assert len(sensors) == len(set(sensors))
        assert case["expected"]["row_count"] == len(sensors)
        assert case["expected"]["column_count"] >= 4
        assert all(
            sensor["source_row"] >= 2
            for sensor in case["expected"]["sensors"]
            if "source_row" in sensor
        )
