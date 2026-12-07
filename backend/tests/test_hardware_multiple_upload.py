import csv
import io
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from docx import Document
from fastapi import HTTPException
from fastapi.testclient import TestClient
from openpyxl import Workbook
from reportlab.pdfgen import canvas

from app.main import app
from auth_test_helpers import clear_admin_auth_override, override_admin_auth
from app.routes.hardware import (
    MAX_FILE_SIZE,
    MAX_MULTIPLE_FILES,
    MAX_MULTIPLE_TOTAL_ROWS,
    _parse_hardware_content,
    _read_csv_robust,
    _read_docx_hardware_tables,
    _read_pdf_hardware_tables,
)


class HardwareMultipleUploadTests(unittest.TestCase):
    def setUp(self):
        override_admin_auth()
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        clear_admin_auth_override()

    def test_openapi_marks_each_upload_as_a_file(self):
        schema = app.openapi()
        request_body = schema["paths"][
            "/api/hardware/analyze-multiple"
        ]["post"]["requestBody"]
        schema_reference = request_body["content"]["multipart/form-data"][
            "schema"
        ]["$ref"]
        schema_name = schema_reference.rsplit("/", 1)[-1]
        files_schema = schema["components"]["schemas"][schema_name][
            "properties"
        ]["files"]

        self.assertEqual(files_schema["type"], "array")
        self.assertEqual(
            files_schema["items"],
            {"type": "string", "format": "binary"},
        )

    def test_semicolon_parser_falls_back_when_sniffer_cannot_detect(self):
        content = (
            b"Date;Product;Production\n"
            b"2026-10-01;Laptop;100\n"
            b"2026-10-02;Desktop;200\n"
        )

        with patch(
            "app.routes.hardware.csv.Sniffer.sniff",
            side_effect=csv.Error("could not determine delimiter"),
        ):
            dataframe = _read_csv_robust(content)

        self.assertEqual(
            dataframe.columns.tolist(),
            ["Date", "Product", "Production"],
        )
        self.assertEqual(dataframe.shape, (2, 3))
        self.assertEqual(dataframe.iloc[1]["Product"], "Desktop")

    def test_parser_skips_comment_preamble_before_hardware_sensor_header(self):
        content = (
            b"# HWiNFO-like hardware export\n"
            b"# Host=LAB-WS-01;Collected=2026-11-30T10:00:00\n"
            b"Sensor;Value;Unit;Device\n"
            b"CPU Package Temperature;87;deg C;Intel Core i7\n"
            b"GPU Temperature;73;C;NVIDIA RTX\n"
            b"# Vendor row;preserved;V;Board\n"
        )

        dataframe = _read_csv_robust(content)

        self.assertEqual(
            dataframe.columns.tolist(),
            ["Sensor", "Value", "Unit", "Device"],
        )
        self.assertEqual(dataframe.shape, (3, 4))
        self.assertEqual(dataframe.iloc[0]["Value"], "87")
        self.assertEqual(dataframe.iloc[1]["Device"], "NVIDIA RTX")
        self.assertEqual(dataframe.iloc[2]["Sensor"], "# Vendor row")

    def test_parser_falls_back_for_unbalanced_quotes(self):
        content = (
            b"Date;Product;Production\n"
            b'2026-10-01;"Laptop;100\n'
            b"2026-10-02;Desktop;200\n"
        )

        dataframe = _read_csv_robust(content)

        self.assertEqual(
            dataframe.columns.tolist(),
            ["Date", "Product", "Production"],
        )
        self.assertEqual(dataframe.shape, (2, 3))
        self.assertEqual(dataframe.iloc[0]["Product"], '"Laptop')
        self.assertEqual(dataframe.iloc[1]["Production"], "200")

    def test_parser_removes_outer_quotes_around_each_csv_line(self):
        content = (
            '"Date;Product;Model;Production;Defects"\n'
            '"2026-10-01;Laptop;ProBook X1;100;2"\n'
            '"2026-10-02;Desktop;WorkStation;200;3"\n'
        ).encode("utf-8")

        dataframe = _read_csv_robust(content)

        self.assertEqual(
            dataframe.columns.tolist(),
            ["Date", "Product", "Model", "Production", "Defects"],
        )
        self.assertEqual(dataframe.shape, (2, 5))
        self.assertEqual(dataframe.iloc[0]["Model"], "ProBook X1")
        self.assertEqual(dataframe.iloc[1]["Production"], "200")

    def test_parser_preserves_quotes_around_delimited_csv_fields(self):
        content = (
            '\ufeff"Date";"Product";"Production"\n'
            '"2026-10-01";"Laptop";"100"\n'
            '"2026-10-02";"Desktop";"200"\n'
        ).encode("utf-8")

        dataframe = _read_csv_robust(content)

        self.assertEqual(dataframe.columns.tolist(), ["Date", "Product", "Production"])
        self.assertEqual(dataframe.shape, (2, 3))
        self.assertEqual(dataframe.iloc[0]["Date"], "2026-10-01")
        self.assertEqual(dataframe.iloc[1]["Production"], "200")

    def test_parser_rejects_more_than_the_configured_row_limit(self):
        content = b"Date,Production\n2026-10-01,10\n2026-10-02,20\n"

        with patch("app.routes.hardware.MAX_HARDWARE_ROWS", 1):
            with self.assertRaises(HTTPException) as error:
                _parse_hardware_content("production.csv", content)

        self.assertEqual(error.exception.status_code, 413)
        self.assertIn("1 dòng", error.exception.detail)

    def test_docx_table_is_read_as_hardware_data(self):
        document = Document()
        table = document.add_table(rows=1, cols=3)
        for cell, value in zip(
            table.rows[0].cells,
            ("Date", "Product", "Production"),
        ):
            cell.text = value
        for row in (
            ("2026-10-01", "Laptop", "100"),
            ("2026-10-02", "Desktop", "200"),
        ):
            cells = table.add_row().cells
            for cell, value in zip(cells, row):
                cell.text = value

        buffer = io.BytesIO()
        document.save(buffer)
        dataframe = _read_docx_hardware_tables(buffer.getvalue())

        self.assertEqual(
            dataframe.columns.tolist(),
            ["Date", "Product", "Production"],
        )
        self.assertEqual(dataframe.shape, (2, 3))
        self.assertEqual(dataframe.iloc[1]["Product"], "Desktop")
        self.assertEqual(dataframe.iloc[1]["Production"], "200")

    def test_pdf_table_is_read_as_hardware_data(self):
        buffer = io.BytesIO()
        pdf = canvas.Canvas(buffer)
        pdf.drawString(40, 750, "Date")
        pdf.drawString(180, 750, "Product")
        pdf.drawString(330, 750, "Production")
        pdf.drawString(40, 730, "2026-10-01")
        pdf.drawString(180, 730, "Laptop")
        pdf.drawString(330, 730, "100")
        pdf.drawString(40, 710, "2026-10-02")
        pdf.drawString(180, 710, "Desktop")
        pdf.drawString(330, 710, "200")
        pdf.save()

        dataframe = _read_pdf_hardware_tables(buffer.getvalue())

        self.assertEqual(
            dataframe.columns.tolist(),
            ["Date", "Product", "Production"],
        )
        self.assertEqual(dataframe.shape, (2, 3))
        self.assertEqual(dataframe.iloc[0]["Product"], "Laptop")
        self.assertEqual(dataframe.iloc[1]["Production"], "200")

    def test_endpoint_prepares_csv_and_xlsx_separately_with_source_names(self):
        excel_buffer = io.BytesIO()
        pd.DataFrame(
            {
                "Model": ["B"],
                "Production": [20],
                "Defects": [2],
            }
        ).to_excel(excel_buffer, index=False)

        response = self.client.post(
            "/api/hardware/analyze-multiple",
            files=[
                ("files", ("first.csv", b"Model,Production\nA,10\n", "text/csv")),
                (
                    "files",
                    (
                        "second.xlsx",
                        excel_buffer.getvalue(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    ),
                ),
            ],
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["analysis_type"], "manufacturing_multi_file")
        self.assertEqual(payload["file_count"], 2)
        self.assertEqual(payload["total_rows"], 2)
        self.assertEqual(payload["status"], "completed")
        self.assertEqual(payload["files_merged"], 2)
        self.assertEqual(payload["total_rows_before_merge"], 2)
        self.assertEqual(payload["total_rows_after_merge"], 2)
        self.assertEqual(payload["duplicate_rows_detected"], 0)
        self.assertEqual(
            [item["filename"] for item in payload["files"]],
            ["first.csv", "second.xlsx"],
        )
        self.assertEqual(
            payload["files"][0]["preview"][0]["_source_file"],
            "first.csv",
        )
        self.assertEqual(
            payload["files"][1]["preview"][0]["_source_file"],
            "second.xlsx",
        )
        self.assertEqual(payload["files"][0]["row_count"], 1)
        self.assertEqual(payload["files"][1]["row_count"], 1)
        multi_profile = payload["multi_dataset_profile"]
        self.assertEqual(multi_profile["dataset_count"], 2)
        self.assertEqual(
            multi_profile["join_policy"]["automatic_join_performed"],
            False,
        )
        self.assertTrue(
            multi_profile["join_policy"]["row_append_merge_performed"]
        )
        self.assertEqual(len(multi_profile["lineage"]), 2)
        self.assertEqual(
            payload["merged_rows"][0]["source_file"],
            "first.csv",
        )
        self.assertEqual(
            payload["schema_columns"][:11],
            [
                "Date",
                "Product",
                "Model",
                "Component",
                "Supplier",
                "Batch",
                "Production",
                "Defects",
                "Downtime",
                "Defect Type",
                "Quality Status",
            ],
        )
        self.assertEqual(
            payload["schema_columns"][-1],
            "source_file",
        )
        self.assertIsNone(payload["merged_rows"][0]["Date"])

    def test_endpoint_analyzes_hardware_inventory_with_standards_test_suite(self):
        workbook = Workbook()
        readme = workbook.active
        readme.title = "README"
        readme.append(["HardwareAI standards test suite"])

        cases = workbook.create_sheet("Group_8_Telemetry")
        cases.append(
            [
                "Test_ID",
                "Test_Area",
                "Standard_or_Source",
                "Input_Format",
                "Raw_Input",
                "Expected_Detection",
                "Expected_Result",
            ]
        )
        cases.append(
            [
                "T08-001",
                "Telemetry",
                "OpenTelemetry",
                "JSON",
                '{"name":"system.cpu.utilization","value":0.42}',
                "OpenTelemetry CPU metric",
                "PASS",
            ]
        )
        criteria = workbook.create_sheet("Expected_Detection")
        criteria.append(["Test_ID", "Expected_Detection"])
        criteria.append(["T08-001", "OpenTelemetry CPU metric"])
        workbook.create_sheet("11_Test_Summary")
        workbook_buffer = io.BytesIO()
        workbook.save(workbook_buffer)

        response = self.client.post(
            "/api/hardware/analyze-multiple",
            files=[
                (
                    "files",
                    (
                        "inventory.csv",
                        (
                            b"Device ID,Device Name,CPU Model,CPU Cores\n"
                            b"HW-001,Workstation Alpha,Xeon W5-2455X,12\n"
                        ),
                        "text/csv",
                    ),
                ),
                (
                    "files",
                    (
                        "HardwareAI_8_Standards_TestSuite.xlsx",
                        workbook_buffer.getvalue(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    ),
                ),
            ],
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["analysis_type"], "hardware_multi_file")
        self.assertEqual(payload["status"], "completed")
        self.assertEqual(payload["files_processed"], 2)
        self.assertEqual(payload["files_analyzed"], 2)
        self.assertEqual(payload["files_failed"], 0)
        self.assertEqual(payload["hardware_records_analyzed"], 1)
        self.assertEqual(payload["test_cases_executed"], 1)
        self.assertEqual(
            [
                file_analysis["analysis_type"]
                for file_analysis in payload["file_analyses"]
            ],
            ["hardware", "hardware_standards_test_suite"],
        )
        self.assertIsNone(payload["dataset_id"])
        self.assertIn("không nối dòng", payload["merge_note"])
        multi_profile = payload["multi_dataset_profile"]
        self.assertEqual(multi_profile["dataset_count"], 2)
        self.assertFalse(
            multi_profile["join_policy"]["automatic_join_performed"]
        )

    def test_endpoint_accepts_mixed_multisheet_workbook_with_event_csv(self):
        workbook = Workbook()
        readme = workbook.active
        readme.title = "README"
        readme.append(["Description", "Notes"])
        readme.append(["Synthetic M14 workbook", "Sheet-level relationship test"])

        inventory = workbook.create_sheet("Hardware_Inventory")
        inventory.append(["device_id", "device_name", "cpu_model"])
        inventory.append(["HW-001", "Workstation Alpha", "Xeon W5"])
        inventory.append(["HW-002", "Workstation Beta", "Xeon W3"])
        inventory.append(["HW-003", "Workstation Gamma", "Xeon Gold"])

        cpu = workbook.create_sheet("CPU_Benchmark")
        cpu.append(
            ["benchmark_id", "device_id", "workload", "benchmark_score", "observed_at"]
        )
        cpu.append(["BEN-001", "HW-001", "render", 1200, "2026-11-10T09:00:00Z"])
        cpu.append(["BEN-002", "HW-002", "render", 980, "2026-11-10T09:05:00Z"])

        gpu = workbook.create_sheet("GPU_Telemetry")
        gpu.append(["device_id", "timestamp", "gpu_temperature_C"])
        gpu.append(["HW-001", "2026-11-10T10:00:00Z", 68])
        gpu.append(["HW-001", "2026-11-10T10:05:00Z", 70])
        gpu.append(["HW-002", "2026-11-10T10:00:00Z", 62])

        storage = workbook.create_sheet("Storage_Health")
        storage.append(["device_id", "storage_model", "observed_at", "temperature_C"])
        storage.append(["HW-001", "NVMe-A", "2026-11-10T10:00:00Z", 38])

        production = workbook.create_sheet("Production_Daily")
        production.append(
            ["plant_id", "line_id", "production_date", "actual_units"]
        )
        production.append(["PLANT-A", "LINE-01", "2026-11-10", 120])

        quality = workbook.create_sheet("Quality_Inspection")
        quality.append(
            ["inspection_id", "inspection_date", "defect_type", "defect_count"]
        )
        quality.append(["QI-001", "2026-11-10", "Surface defect", 2])

        workbook_buffer = io.BytesIO()
        workbook.save(workbook_buffer)
        fixture_path = (
            Path(__file__).resolve().parents[1]
            / "test_data"
            / "m14_multifile_events.csv"
        )
        event_csv = fixture_path.read_bytes()

        response = self.client.post(
            "/api/hardware/analyze-multiple",
            files=[
                (
                    "files",
                    (
                        "HardwareAI_M14_MultiSheet_Test.xlsx",
                        workbook_buffer.getvalue(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    ),
                ),
                (
                    "files",
                    (
                        "HardwareAI_M14_MultiFile_Events_Test.csv",
                        event_csv,
                        "text/csv",
                    ),
                ),
            ],
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["analysis_type"], "hardware_multi_file")
        self.assertEqual(payload["files_analyzed"], 2)
        self.assertEqual(payload["files_incompatible"], 0)
        self.assertEqual(payload["files_failed"], 0)
        self.assertEqual(
            [item["status"] for item in payload["file_analyses"]],
            ["analyzed", "analyzed"],
        )
        self.assertEqual(
            payload["file_analyses"][0]["analysis_type"],
            "multi_domain_workbook",
        )

        multi_profile = payload["multi_dataset_profile"]
        self.assertEqual(multi_profile["dataset_count"], 2)
        workbook_profile = multi_profile["datasets"][0]
        self.assertTrue({
            "hardware",
            "cpu",
            "gpu",
            "storage",
            "thermal",
            "telemetry",
            "manufacturing",
            "production",
            "quality",
        } <= set(workbook_profile["domains"]))
        self.assertEqual(
            {table["source_sheet"] for table in workbook_profile["tables"]},
            {
                "README",
                "Hardware_Inventory",
                "CPU_Benchmark",
                "GPU_Telemetry",
                "Storage_Health",
                "Production_Daily",
                "Quality_Inspection",
            },
        )
        inventory_relationship = next(
            relationship
            for relationship in multi_profile["relationships"]
            if relationship["source_sheet"] == "Hardware_Inventory"
        )
        self.assertEqual(inventory_relationship["cardinality"], "one_to_many")
        self.assertEqual(inventory_relationship["status"], "partial_match")
        self.assertEqual(inventory_relationship["matched_distinct_values"], 3)
        self.assertEqual(inventory_relationship["target_missing_key_count"], 1)
        event_id_key = next(
            key
            for key in multi_profile["datasets"][1]["candidate_key_columns"]
            if key["source_column"] == "event_id"
        )
        self.assertEqual(event_id_key["distinct_count"], 4)
        self.assertEqual(event_id_key["duplicate_count"], 1)
        self.assertEqual(event_id_key["unique_ratio"], 0.8)
        gpu_alignment = next(
            alignment
            for alignment in multi_profile["temporal_alignments"]
            if alignment["source_sheets"][0] == "GPU_Telemetry"
        )
        self.assertEqual(gpu_alignment["status"], "overlapping")
        self.assertFalse(
            multi_profile["join_policy"]["automatic_join_performed"]
        )
        self.assertFalse(
            multi_profile["join_policy"]["row_append_merge_performed"]
        )

    def test_semicolon_csv_is_parsed_and_defect_type_alias_is_normalized(self):
        semicolon_csv = (
            "Date;Product;Model;Component;Supplier;Batch;"
            "Defect_Type;Production;Defects;Downtime\n"
            "2026-10-01;Laptop;Model A;Screen;Supplier X;Batch 1;"
            "Dead pixel;100;2;5\n"
        ).encode("utf-8")

        response = self.client.post(
            "/api/hardware/analyze-multiple",
            files=[
                (
                    "files",
                    ("hardware_quality_test.csv", semicolon_csv, "text/csv"),
                ),
                (
                    "files",
                    (
                        "production_test.csv",
                        b"Date,Model,Production\n2026-10-02,Model B,200\n",
                        "text/csv",
                    ),
                ),
            ],
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["files_merged"], 2)
        self.assertEqual(payload["total_rows_after_merge"], 2)
        quality_file = payload["files"][0]
        self.assertIn("Production", quality_file["columns"])
        self.assertIn("Defect Type", quality_file["columns"])
        self.assertNotIn("Defect_Type", quality_file["columns"])
        self.assertEqual(
            payload["merged_rows"][0]["Defect Type"],
            "Dead pixel",
        )
        self.assertEqual(
            payload["merged_rows"][0]["source_file"],
            "hardware_quality_test.csv",
        )

    def test_semicolon_and_comma_files_merge_all_42_rows(self):
        quality_rows = [
            (
                f"2026-10-{day:02d};Laptop;Model A;Screen;Supplier X;"
                f"Batch {day};Dead pixel;100;2;5"
            )
            for day in range(1, 20)
        ]
        production_rows = [
            (
                f"2026-11-{day:02d},Laptop,Model B,Battery,"
                f"Supplier Y,Batch {day},,200,3,4"
            )
            for day in range(1, 24)
        ]
        quality_csv = (
            "Date;Product;Model;Component;Supplier;Batch;"
            "Defect_Type;Production;Defects;Downtime\n"
            + "\n".join(quality_rows)
            + "\n"
        ).encode("utf-8")
        production_csv = (
            "Date,Product,Model,Component,Supplier,Batch,"
            "Defect Type,Production,Defects,Downtime\n"
            + "\n".join(production_rows)
            + "\n"
        ).encode("utf-8")

        response = self.client.post(
            "/api/hardware/analyze-multiple",
            files=[
                ("files", ("hardware_quality_test.csv", quality_csv, "text/csv")),
                ("files", ("production_test.csv", production_csv, "text/csv")),
            ],
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["files_processed"], 2)
        self.assertEqual(payload["files_valid"], 2)
        self.assertEqual(payload["files_merged"], 2)
        self.assertEqual(payload["files_skipped"], 0)
        self.assertEqual(payload["total_rows_after_merge"], 42)
        self.assertEqual(payload["rows_skipped"], 0)
        self.assertEqual(
            [report["rows_merged"] for report in payload["file_reports"]],
            [19, 23],
        )
        self.assertEqual(
            payload["files"][0]["columns"][:10],
            [
                "Date",
                "Product",
                "Model",
                "Component",
                "Supplier",
                "Batch",
                "Defect Type",
                "Production",
                "Defects",
                "Downtime",
            ],
        )

    def test_endpoint_normalizes_known_aliases_and_reports_invalid_values(self):
        response = self.client.post(
            "/api/hardware/analyze-multiple",
            files=[
                (
                    "files",
                    (
                        "January.csv",
                        (
                            b"DATE,Product Name,Model,Production,Defects\n"
                            b"2026-01-15,Widget,M1,\"1,200\",5\n"
                        ),
                        "text/csv",
                    ),
                ),
                (
                    "files",
                    (
                        "March.csv",
                        (
                            b"Date,Product Name,Model,Production,Defects\n"
                            b"01/02/2026,Widget,M1,\"1,2\",-1\n"
                        ),
                        "text/csv",
                    ),
                ),
            ],
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["status"], "completed_with_warnings")
        self.assertEqual(payload["files_valid"], 1)
        self.assertEqual(payload["files_with_warnings"], 1)

        january, march = payload["file_reports"]
        self.assertEqual(january["status"], "merged")
        self.assertEqual(january["validation_status"], "valid")
        self.assertEqual(january["column_mapping"]["DATE"], "Date")
        self.assertEqual(
            january["column_mapping"]["Product Name"],
            "Product",
        )
        self.assertEqual(
            january["missing_values"]["Component"],
            1,
        )
        self.assertNotIn("Component", january["missing_required_columns"])
        self.assertEqual(march["status"], "merged_with_warnings")
        self.assertEqual(march["validation_status"], "warning")
        self.assertEqual(march["invalid_dates"], 1)
        self.assertEqual(march["invalid_numeric_values"], 1)
        self.assertEqual(march["negative_values"], 1)
        self.assertEqual(
            payload["files"][0]["preview"][0]["Production"],
            1200.0,
        )
        self.assertEqual(
            payload["files"][1]["preview"][0]["Date"],
            "01/02/2026",
        )
        self.assertEqual(payload["files_merged"], 2)
        self.assertEqual(payload["duplicate_rows_detected"], 0)
        self.assertEqual(
            payload["merged_rows"][0]["Production"],
            1200.0,
        )
        self.assertEqual(
            payload["merged_rows"][1]["Production"],
            "1,2",
        )
        self.assertEqual(payload["merged_rows"][1]["Defects"], -1)

    def test_existing_source_column_is_preserved(self):
        response = self.client.post(
            "/api/hardware/analyze-multiple",
            files=[
                (
                    "files",
                    (
                        "first.csv",
                        (
                            b"Model,Production,_source_file,source_file\n"
                            b"A,100,original-source-column,original-value\n"
                        ),
                        "text/csv",
                    ),
                ),
                ("files", ("second.csv",                 b"Model,Production\nB,50\n", "text/csv")),
            ],
        )

        self.assertEqual(response.status_code, 200)
        item = response.json()["files"][0]
        self.assertEqual(item["source_column"], "_source_file_")
        self.assertEqual(
            item["preview"][0]["source_file"],
            "original-value",
        )
        self.assertEqual(
            item["preview"][0]["_source_file"],
            "original-source-column",
        )
        self.assertEqual(item["preview"][0]["_source_file_"], "first.csv")
        self.assertEqual(
            response.json()["merged_rows"][0]["source_file"],
            "first.csv",
        )
        self.assertEqual(
            response.json()["merged_rows"][0]["source_file_original"],
            "original-value",
        )

    def test_endpoint_requires_at_least_two_files(self):
        response = self.client.post(
            "/api/hardware/analyze-multiple",
            files=[
                ("files", ("only.csv", b"Model\nA\n", "text/csv")),
            ],
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("ít nhất hai file", response.json()["detail"])

    def test_endpoint_rejects_more_than_maximum_file_count(self):
        response = self.client.post(
            "/api/hardware/analyze-multiple",
            files=[
                ("files", (f"file-{index}.csv", b"Model\nA\n", "text/csv"))
                for index in range(MAX_MULTIPLE_FILES + 1)
            ],
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn(
            f"tối đa {MAX_MULTIPLE_FILES} file",
            response.json()["detail"],
        )

    def test_each_file_is_validated_independently(self):
        response = self.client.post(
            "/api/hardware/analyze-multiple",
            files=[
                (
                    "files",
                    ("first.csv", b"Production\n10\n", "text/csv"),
                ),
                ("files", ("unsupported.bin", b"{}", "application/octet-stream")),
            ],
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["files_failed"], 1)
        self.assertIn("unsupported.bin", payload["file_reports"][1]["filename"])
        self.assertIn(
            "Chỉ hỗ trợ file",
            payload["file_reports"][1]["error"],
        )

    def test_file_size_limit_is_applied_to_each_upload(self):
        response = self.client.post(
            "/api/hardware/analyze-multiple",
            files=[
                (
                    "files",
                    ("first.csv", b"Production\n10\n", "text/csv"),
                ),
                (
                    "files",
                    ("too-large.csv", b"x" * (MAX_FILE_SIZE + 1), "text/csv"),
                ),
            ],
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["files_failed"], 1)
        self.assertIn("too-large.csv", payload["file_reports"][1]["filename"])
        self.assertIn("10MB", payload["file_reports"][1]["error"])

    def test_multiple_upload_total_size_is_bounded(self):
        with patch(
            "app.routes.hardware.MAX_MULTIPLE_TOTAL_SIZE",
            20,
        ):
            response = self.client.post(
                "/api/hardware/analyze-multiple",
                files=[
                    ("files", ("first.csv", b"Date,Production\n", "text/csv")),
                    ("files", ("second.csv", b"Date,Production\n", "text/csv")),
                ],
            )

        self.assertEqual(response.status_code, 413)
        self.assertIn("Tổng dung lượng", response.json()["detail"])

    def test_multiple_upload_total_rows_are_bounded(self):
        with patch(
            "app.routes.hardware.MAX_MULTIPLE_TOTAL_ROWS",
            1,
        ):
            response = self.client.post(
                "/api/hardware/analyze-multiple",
                files=[
                    (
                        "files",
                        ("first.csv", b"Date,Production\n2026-10-01,10\n", "text/csv"),
                    ),
                    (
                        "files",
                        ("second.csv", b"Date,Production\n2026-10-02,20\n", "text/csv"),
                    ),
                ],
            )

        self.assertEqual(response.status_code, 413)
        self.assertIn(
            "vượt quá giới hạn 1 dòng",
            response.json()["detail"],
        )

    def test_large_merged_response_is_truncated_with_indicator(self):
        with patch("app.routes.hardware.MAX_MERGED_RESPONSE_ROWS", 1):
            response = self.client.post(
                "/api/hardware/analyze-multiple",
                files=[
                    (
                        "files",
                        (
                            "first.csv",
                            b"Date,Product,Production\n2026-10-01,A,10\n",
                            "text/csv",
                        ),
                    ),
                    (
                        "files",
                        (
                            "second.csv",
                            b"Date,Product,Production\n2026-10-02,B,20\n",
                            "text/csv",
                        ),
                    ),
                ],
            )

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(len(payload["merged_rows"]), 1)
        self.assertTrue(payload["merged_rows_truncated"])

    def test_dataset_cache_rejects_a_dataset_over_its_memory_budget(self):
        with patch(
            "app.services.multi_file_service.MAX_CACHED_DATASET_BYTES",
            1,
        ):
            response = self.client.post(
                "/api/hardware/analyze-multiple",
                files=[
                    (
                        "files",
                        ("first.csv", b"Date,Product,Production\n2026-10-01,A,10\n", "text/csv"),
                    ),
                    (
                        "files",
                        ("second.csv", b"Date,Product,Production\n2026-10-02,B,20\n", "text/csv"),
                    ),
                ],
            )

        self.assertEqual(response.status_code, 413)
        self.assertIn("bộ nhớ tạm", response.json()["detail"])

    def test_missing_required_column_fails_only_that_file(self):
        response = self.client.post(
            "/api/hardware/analyze-multiple",
            files=[
                (
                    "files",
                    ("valid.csv", b"Production\n100\n", "text/csv"),
                ),
                (
                    "files",
                    ("missing.csv", b"Date,Product\n2026-01-01,A\n", "text/csv"),
                ),
            ],
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["status"], "completed_with_warnings")
        self.assertEqual(payload["files_valid"], 1)
        self.assertEqual(payload["files_failed"], 1)
        failed_report = payload["file_reports"][1]
        self.assertEqual(failed_report["status"], "skipped")
        self.assertEqual(failed_report["validation_status"], "failed")
        self.assertEqual(failed_report["missing_required_columns"], ["Production"])
        self.assertEqual(payload["files_merged"], 1)
        self.assertEqual(payload["files_skipped"], 1)
        self.assertEqual(payload["rows_skipped"], 1)
        self.assertEqual(payload["total_rows_after_merge"], 1)

    def test_defect_type_is_not_mapped_to_component(self):
        response = self.client.post(
            "/api/hardware/analyze-multiple",
            files=[
                (
                    "files",
                    (
                        "first.csv",
                        b"Production,Defect Type\n100,Scratch\n",
                        "text/csv",
                    ),
                ),
                ("files", ("second.csv", b"Production\n50\n", "text/csv")),
            ],
        )

        self.assertEqual(response.status_code, 200)
        report = response.json()["file_reports"][0]
        self.assertIn("Component", report["missing_optional_columns"])
        self.assertIn("Defect Type", response.json()["files"][0]["columns"])
        self.assertNotIn("Component", response.json()["files"][0]["columns"])

    def test_alias_collisions_fail_without_picking_a_column(self):
        response = self.client.post(
            "/api/hardware/analyze-multiple",
            files=[
                (
                    "files",
                    (
                        "conflict.csv",
                        b"Production,Output\n100,90\n",
                        "text/csv",
                    ),
                ),
                ("files", ("valid.csv", b"Production\n50\n", "text/csv")),
            ],
        )

        self.assertEqual(response.status_code, 200)
        report = response.json()["file_reports"][0]
        self.assertEqual(report["status"], "skipped")
        self.assertEqual(report["validation_status"], "failed")
        self.assertIn("Production", report["error"])

    def test_exact_duplicates_are_reported_but_not_removed(self):
        row = b"Date,Product,Model,Production,Defects\n2026-10-01,Laptop,X1,1200,25\n"
        response = self.client.post(
            "/api/hardware/analyze-multiple",
            files=[
                ("files", ("January.csv", row, "text/csv")),
                ("files", ("February.csv", row, "text/csv")),
            ],
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["status"], "completed_with_warnings")
        self.assertEqual(payload["duplicate_rows_detected"], 1)
        self.assertEqual(payload["total_rows_before_merge"], 2)
        self.assertEqual(payload["total_rows_after_merge"], 2)
        self.assertEqual(payload["rows_skipped"], 0)
        self.assertEqual(len(payload["merged_rows"]), 2)
        self.assertEqual(
            [row["source_file"] for row in payload["merged_rows"]],
            ["January.csv", "February.csv"],
        )
        self.assertEqual(payload["file_reports"][0]["status"], "merged")
        self.assertEqual(
            payload["file_reports"][1]["status"],
            "merged_with_warnings",
        )
        self.assertEqual(
            payload["file_reports"][1]["duplicate_rows_detected"],
            1,
        )

    def test_duplicate_detection_keeps_distinct_rows_for_same_product_model(self):
        response = self.client.post(
            "/api/hardware/analyze-multiple",
            files=[
                (
                    "files",
                    (
                        "shifts.csv",
                        (
                            b"Date,Product,Model,Production,Defects\n"
                            b"2026-10-01,Laptop,X1,1200,25\n"
                            b"2026-10-01,Laptop,X1,600,12\n"
                        ),
                        "text/csv",
                    ),
                ),
                (
                    "files",
                    ("other.csv", b"Production\n10\n", "text/csv"),
                ),
            ],
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["duplicate_rows_detected"], 0)
        self.assertEqual(payload["total_rows_after_merge"], 3)

    def test_row_quality_counts_are_reported_per_metric_and_aggregated(self):
        mixed_quality_csv = (
            b"Date,Model,Production,Defects,Downtime\n"
            b"2026-10-01,A,100,2,5\n"
            b"invalid-date,B,invalid,3,\n"
            b",C,0,0,-1\n"
        )
        response = self.client.post(
            "/api/hardware/analyze-multiple",
            files=[
                ("files", ("mixed.csv", mixed_quality_csv, "text/csv")),
                (
                    "files",
                    ("production.csv", b"Model,Production\nD,50\n", "text/csv"),
                ),
            ],
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        mixed_report, production_report = payload["file_reports"]

        self.assertEqual(payload["rows_merged"], 4)
        self.assertEqual(payload["rows_with_warnings"], 2)
        self.assertEqual(
            mixed_report["rows_valid_for_kpi"],
            {
                "production": 2,
                "defects": 3,
                "defect_rate": 2,
                "downtime": 1,
            },
        )
        self.assertEqual(
            mixed_report["rows_excluded_from_analysis"],
            {
                "production": 1,
                "defects": 0,
                "defect_rate": 1,
                "downtime": 2,
                "time_series": 2,
            },
        )
        self.assertEqual(
            production_report["rows_valid_for_kpi"],
            {
                "production": 1,
                "defects": 0,
                "defect_rate": 0,
                "downtime": 0,
            },
        )
        self.assertEqual(
            payload["rows_valid_for_kpi"],
            {
                "production": 3,
                "defects": 3,
                "defect_rate": 2,
                "downtime": 1,
            },
        )
        self.assertEqual(
            payload["rows_excluded_from_analysis"],
            {
                "production": 1,
                "defects": 1,
                "defect_rate": 2,
                "downtime": 3,
                "time_series": 3,
            },
        )


if __name__ == "__main__":
    unittest.main()
