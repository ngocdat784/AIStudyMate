import io
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from openpyxl import Workbook
from PIL import Image

from app.services.hardware_knowledge_base import profile_hardware_dataframe
from app.services.hardware_standards import detect_hardware_standards
from app.services.universal_file_intelligence import parse_universal_file


class UniversalFileIntelligenceTests(unittest.TestCase):
    def test_csv_preserves_non_value_statuses_and_zero(self):
        result = parse_universal_file(
            "hardware_status.csv",
            (
                b"Device ID,Health Status,Reading\n"
                b"HW-001,N/A,0\n"
                b"HW-002,not measured,0\n"
            ),
        )

        records = result["frames"][0]["records"]
        self.assertEqual(records[0]["Health Status"], "N/A")
        self.assertEqual(records[0]["Reading"], "0")
        self.assertEqual(records[1]["Health Status"], "not measured")

    def test_json_nested_array_is_flattened_without_losing_values(self):
        content = json.dumps({
            "system": {"name": "HW-01"},
            "devices": [
                {"type": "CPU", "temperature": "42 C"},
                {"type": "GPU", "temperature": "67 C"},
            ],
        }).encode()

        result = parse_universal_file("hardware.json", content)

        self.assertEqual(result["extension"], ".json")
        self.assertGreater(result["table_count"], 0)
        self.assertEqual(result["row_count"], 2)
        self.assertTrue(result["preservation"]["raw_values_preserved"])
        self.assertTrue({"temperature", "type"} <= set(
            result["frames"][0]["records"][0].keys()
        ))

    def test_json_nested_object_array_expands_rows_and_preserves_parent_fields(self):
        content = json.dumps({
            "System": {"Manufacturer": "ExampleTech"},
            "MemoryDevice": [
                {"Locator": "DIMM_A1", "Size_GB": 16, "Type": "DDR5"},
                {"Locator": "DIMM_B1", "Size_GB": 16, "Type": "DDR5"},
            ],
        }).encode()

        result = parse_universal_file("memory_inventory.json", content)

        self.assertEqual(result["row_count"], 2)
        records = result["frames"][0]["records"]
        self.assertEqual(
            [record["MemoryDevice.Locator"] for record in records],
            ["DIMM_A1", "DIMM_B1"],
        )
        self.assertTrue(all(
            record["System.Manufacturer"] == "ExampleTech"
            for record in records
        ))

    def test_xml_is_converted_to_device_rows(self):
        content = b"""<inventory>
  <device><name>CPU-01</name><temperature>42 C</temperature></device>
  <device><name>GPU-01</name><temperature>67 C</temperature></device>
</inventory>"""

        result = parse_universal_file("inventory.xml", content)

        self.assertEqual(result["table_count"], 1)
        self.assertEqual(result["row_count"], 4)
        self.assertIn("cpu", result["detected_domains"])

    def test_text_log_detection_separates_timestamped_events(self):
        content = (
            b"2026-11-28T08:00:00+07:00 CPU temperature 42 C\n"
            b"2026-11-28T08:01:00+07:00 GPU voltage 12 V\n"
        )

        result = parse_universal_file("hwinfo.log", content)

        self.assertEqual(result["table_count"], 1)
        self.assertEqual(result["row_count"], 2)
        record = result["frames"][0]["records"][0]
        self.assertIn("Timestamp", record)

    def test_csv_detects_header_not_assumed_at_first_line(self):
        content = (
            b"Hardware report generated 2026-11-28\n"
            b"\n"
            b"Component,Temperature,Voltage\n"
            b"CPU,42 C,1.2 V\n"
            b"GPU,67 C,12 V\n"
        )

        result = parse_universal_file("hwinfo.csv", content)

        self.assertEqual(result["table_count"], 1)
        self.assertEqual(result["row_count"], 2)
        record = result["frames"][0]["records"][0]
        self.assertEqual(record["Component"], "CPU")
        self.assertIn("temperature", result["detected_domains"])

    def test_html_extracts_multiple_tables(self):
        content = b"""<html><body>
<table><tr><th>CPU</th><th>Temperature</th></tr><tr><td>CPU-01</td><td>42 C</td></tr></table>
<table><tr><th>GPU</th><th>Voltage</th></tr><tr><td>GPU-01</td><td>12 V</td></tr></table>
</body></html>"""

        result = parse_universal_file("hardware.html", content)

        self.assertEqual(result["table_count"], 2)
        self.assertEqual(result["row_count"], 2)

    def test_xlsx_reads_multiple_sheets_and_preserves_source_sheet(self):
        workbook = Workbook()
        cpu = workbook.active
        cpu.title = "CPU"
        cpu.append(["CPU", "Cores", "Temperature"])
        cpu.append(["CPU-01", 16, "42 C"])
        gpu = workbook.create_sheet("GPU")
        gpu.append(["GPU", "VRAM", "Temperature"])
        gpu.append(["GPU-01", "24 GB", "67 C"])
        output = io.BytesIO()
        workbook.save(output)

        result = parse_universal_file("hwinfo.xlsx", output.getvalue())

        self.assertEqual(result["table_count"], 2)
        self.assertEqual(result["row_count"], 2)
        all_rows = [
            row
            for frame in result["frames"]
            for row in frame["records"]
        ]
        self.assertTrue({"CPU", "GPU"} <= {
            row["_source_sheet"] for row in all_rows
        })

    def test_png_uses_universal_metadata_when_ocr_is_unavailable(self):
        image = Image.new("RGB", (32, 24), "white")
        output = io.BytesIO()
        image.save(output, format="PNG")

        with patch(
            "app.services.document_table_extractor.extract_document_tables_with_gemini",
            side_effect=RuntimeError("OCR unavailable"),
        ):
            result = parse_universal_file("spec.png", output.getvalue())

        self.assertEqual(result["extension"], ".png")
        self.assertGreater(result["table_count"], 0)
        self.assertEqual(result["frames"][0]["records"][0]["Width"], 32)
        self.assertTrue(result["preservation"]["raw_values_preserved"])

    def test_parquet_is_supported_when_pyarrow_is_available(self):
        try:
            frame = pd.DataFrame({
                "GPU": ["GPU-01"],
                "Temperature": ["67 C"],
            })
            output = io.BytesIO()
            frame.to_parquet(output, index=False)
        except Exception as error:
            self.skipTest(f"Parquet engine unavailable: {error}")

        result = parse_universal_file("telemetry.parquet", output.getvalue())

        self.assertEqual(result["row_count"], 1)
        self.assertEqual(
            result["frames"][0]["records"][0]["GPU"],
            "GPU-01",
        )

    def test_prometheus_exposition_preserves_labels_units_and_timestamps(self):
        content = (
            b"# HELP hw_cpu_utilization CPU utilization\n"
            b"# TYPE hw_cpu_utilization gauge\n"
            b"# UNIT hw_cpu_utilization percent\n"
            b'hw_cpu_utilization{cpu="0",host="node-a",path="rack\\nA"} 72.5 1700000000000\n'
        )

        result = parse_universal_file("host.metrics", content)

        self.assertEqual(result["table_count"], 1)
        telemetry = result["telemetry"]
        record = telemetry["records"][0]
        self.assertEqual(record["metric_name_raw"], "hw_cpu_utilization")
        self.assertEqual(record["canonical_metric"], "cpu.utilization")
        self.assertEqual(record["numeric_value"], 72.5)
        self.assertEqual(record["unit_raw"], "percent")
        self.assertEqual(record["timestamp_raw"], "1700000000000")
        self.assertEqual(
            record["attributes"],
            {"cpu": "0", "host": "node-a", "path": "rack\nA"},
        )
        self.assertIn(
            "prometheus_exposition",
            {profile["id"] for profile in telemetry["source_profiles"]},
        )
        self.assertEqual(telemetry["record_validation"]["status"], "valid")

    def test_opentelemetry_metrics_json_preserves_convention_metadata(self):
        content = json.dumps({
            "resourceMetrics": [{
                "resource": {
                    "attributes": [
                        {"key": "host.name", "value": {"stringValue": "node-a"}},
                    ],
                },
                "scopeMetrics": [{
                    "scope": {"name": "system-metrics", "version": "1.2.0"},
                    "schemaUrl": "https://opentelemetry.io/schemas/1.30.0",
                    "metrics": [{
                        "name": "hw.cpu.utilization",
                        "unit": "1",
                        "gauge": {
                            "dataPoints": [{
                                "asDouble": 0.72,
                                "timeUnixNano": "1764320400000000000",
                                "attributes": [
                                    {"key": "cpu", "value": {"intValue": "0"}},
                                ],
                            }],
                        },
                    }, {
                        "name": "hw.memory.usage",
                        "unit": "By",
                        "sum": {
                            "aggregationTemporality": 2,
                            "isMonotonic": True,
                            "dataPoints": [{
                                "asInt": "1024",
                                "timeUnixNano": "1764320400000000000",
                            }],
                        },
                    }],
                }],
            }],
        }).encode()

        result = parse_universal_file("otel.json", content)

        record = result["telemetry"]["records"][0]
        self.assertEqual(record["canonical_metric"], "cpu.utilization")
        self.assertEqual(record["value_raw"], 0.72)
        self.assertEqual(record["unit_raw"], "1")
        self.assertEqual(record["timestamp_raw"], "1764320400000000000")
        self.assertEqual(record["attributes"], {"cpu": "0"})
        self.assertEqual(
            record["resource_attributes"],
            {"host.name": "node-a"},
        )
        self.assertEqual(
            record["schema_url"],
            "https://opentelemetry.io/schemas/1.30.0",
        )
        sum_record = result["telemetry"]["records"][1]
        self.assertEqual(sum_record["metric_type"], "sum")
        self.assertEqual(sum_record["temporality"], "cumulative")
        self.assertEqual(sum_record["numeric_value"], 1024)
        self.assertIn(
            "opentelemetry_metrics_json",
            {
                profile["id"]
                for profile in result["telemetry"]["source_profiles"]
            },
        )
        self.assertEqual(result["telemetry"]["record_validation"]["status"], "valid")

    def test_source_profiles_require_source_or_structural_evidence(self):
        generic = (
            b"Sensor Name,Current,Minimum,Maximum,Average\n"
            b"CPU temperature,42 C,40 C,70 C,55 C\n"
        )
        generic_result = parse_universal_file("sensors.csv", generic)
        self.assertEqual(generic_result["telemetry"]["source_profiles"], [])

        report_result = parse_universal_file("hwinfo-report.csv", generic)
        profile = report_result["telemetry"]["source_profiles"][0]
        self.assertEqual(profile["id"], "hwinfo_report")
        self.assertEqual(profile["confidence"], "high")

    def test_comment_preamble_is_preserved_and_sensor_table_domains_are_detected(self):
        content = (
            b"# HWiNFO-like hardware export\n"
            b"# Host=LAB-WS-01;Collected=2026-11-30T10:00:00\n"
            b"Sensor;Value;Unit;Device\n"
            b"CPU Package Temperature;87;deg C;Intel Core i7\n"
            b"GPU Memory Used;8.4;GiB;NVIDIA RTX\n"
        )

        result = parse_universal_file("hwinfo.csv", content)

        self.assertEqual(result["table_count"], 1)
        self.assertEqual(result["row_count"], 2)
        self.assertEqual(
            result["document_structure"]["tables"][0]["headers"],
            ["Sensor", "Value", "Unit", "Device"],
        )
        self.assertEqual(
            result["document_structure"]["metadata_lines"],
            [
                "# HWiNFO-like hardware export",
                "# Host=LAB-WS-01;Collected=2026-11-30T10:00:00",
            ],
        )
        self.assertTrue({"cpu", "gpu", "memory", "telemetry"} <= set(
            result["detected_domains"]
        ))

    def test_phase2_sensor_csv_semantics_and_metadata(self):
        fixture_path = (
            Path(__file__).parents[1]
            / "test_data"
            / "phase2_universal_csv_test.csv"
        )
        content = fixture_path.read_bytes()
        result = parse_universal_file(
            fixture_path.name,
            content,
        )

        telemetry = result["telemetry"]
        records = telemetry["records"]
        self.assertEqual(len(records), 6)
        self.assertEqual(
            [record["canonical_metric"] for record in records],
            [
                "cpu.temperature",
                "voltage",
                "gpu.temperature",
                "memory.used",
                "memory.clock",
                "fan.speed",
            ],
        )
        self.assertEqual(
            [record["unit_normalized"] for record in records],
            ["Cel", "V", "Cel", "GiBy", "MHz", "rpm"],
        )
        self.assertEqual(
            [record["normalized_unit"] for record in records],
            ["Cel", "V", "Cel", "By", "Hz", "rpm"],
        )
        self.assertTrue(all(
            record["unit_compatibility"] == "compatible"
            for record in records
        ))
        self.assertTrue(all(
            record["unit_normalization_status"] == "normalized"
            for record in records
        ))
        self.assertTrue(records[3]["conversion_applied"])
        self.assertEqual(records[3]["normalized_unit"], "By")
        self.assertEqual(records[4]["normalized_value"], 2_800_000_000)
        self.assertEqual(
            [record["attributes"]["hardware.device_label"] for record in records],
            [
                "Intel Core i7-13700K",
                "Intel Core i7-13700K",
                "NVIDIA RTX 4070",
                "NVIDIA RTX 4070",
                "DDR5",
                "CPU Fan",
            ],
        )
        self.assertEqual(
            telemetry["resource_attributes"],
            {"host.name": "LAB-WS-01"},
        )
        self.assertEqual(
            {record["timestamp_raw"] for record in records},
            {"2026-11-30T10:00:00"},
        )
        self.assertEqual(telemetry["timestamp_scope"], "document")
        self.assertEqual(telemetry["record_validation"]["status"], "valid")
        self.assertEqual(
            telemetry["source_profiles"][0]["id"],
            "generic_sensor_csv",
        )
        self.assertIsNone(
            telemetry["source_profiles"][0]["standard_id"],
        )
        mismatched_unit_result = parse_universal_file(
            fixture_path.name,
            content.replace(b";1.31;V;", b";1.31;deg C;"),
        )
        mismatched_voltage = mismatched_unit_result["telemetry"]["records"][1]
        self.assertEqual(mismatched_voltage["value_raw"], "1.31")
        self.assertEqual(mismatched_voltage["numeric_value"], 1.31)
        self.assertEqual(mismatched_voltage["unit_raw"], "deg C")
        self.assertEqual(mismatched_voltage["unit_normalized"], "Cel")
        self.assertEqual(mismatched_voltage["unit_compatibility"], "incompatible")

        dataframe = pd.DataFrame(result["frames"][0]["records"])
        profile = profile_hardware_dataframe(dataframe)
        self.assertEqual(
            set(profile["hardware_categories"]),
            {
                "cpu_processor",
                "gpu_graphics",
                "memory",
                "monitoring_telemetry",
                "power_thermal",
            },
        )
        self.assertEqual(len(profile["recognized_sensors"]), 6)
        self.assertTrue(profile["raw_values_preserved"])
        device_column = next(
            column
            for column in result["document_structure"]["tables"][0]["columns"]
            if column["name"] == "Device"
        )
        self.assertEqual(device_column["units"], [])
        unit_mapping_keys = {
            (item["source_column"], item["source_unit"])
            for item in profile["unit_mappings"]
        }
        self.assertEqual(len(unit_mapping_keys), len(profile["unit_mappings"]))

        standards = detect_hardware_standards(dataframe)
        self.assertEqual(standards["detected_ids"].count("DDR5"), 1)
        self.assertNotIn("INTEL64_IA32", standards["detected_ids"])
        self.assertNotIn("CUDA", standards["detected_ids"])
        self.assertTrue(
            set(profile["hardware_categories"])
            <= {
                standard["category"]
                for standard in standards["related_standards"]
            }
        )
        self.assertTrue(all(
            not standard["detected"]
            and not standard["evidence_validated"]
            for standard in standards["related_standards"]
        ))

    def test_supplied_json_schema_reports_instance_validation(self):
        result = parse_universal_file(
            "inventory.json",
            b'{"cpu":{"cores":8}}',
            json_schema={
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "type": "object",
                "required": ["cpu"],
            },
        )

        self.assertTrue(result["input_schema_validation"]["valid"])
        self.assertEqual(result["input_schema_validation"]["errors"], [])

        invalid_result = parse_universal_file(
            "inventory.json",
            b'{"cpu":{"cores":8}}',
            json_schema={
                "type": "object",
                "required": ["gpu"],
            },
        )
        self.assertFalse(invalid_result["input_schema_validation"]["valid"])
        self.assertEqual(
            invalid_result["input_schema_validation"]["errors"][0]["path"],
            [],
        )


if __name__ == "__main__":
    unittest.main()
