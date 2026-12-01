import io
import json
import unittest
from unittest.mock import patch

import pandas as pd
from openpyxl import Workbook
from PIL import Image

from app.services.universal_file_intelligence import parse_universal_file


class UniversalFileIntelligenceTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
