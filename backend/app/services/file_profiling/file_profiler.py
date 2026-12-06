from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Any
import zipfile

import pandas as pd
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException

from app.services.file_profiling.data_type_detector import (
    detect_data_types,
    detect_value_types,
)
from app.services.file_profiling.domain_detector import detect_domains
from app.services.file_profiling.entity_detector import detect_entities
from app.services.file_profiling.file_metadata import build_file_metadata
from app.services.file_profiling.profiling_result import build_profiling_result
from app.services.file_profiling.quality_profiler import profile_quality
from app.services.file_profiling.schema_detector import detect_structure
from app.services.file_profiling.semantic_mapper import map_sheet_columns
from app.services.file_profiling.sheet_classifier import classify_sheets
from app.services.file_profiling.temporal_detector import detect_temporal
from app.services.file_profiling.unit_detector import detect_units
from app.services.hardware_knowledge_base import profile_hardware_dataframe
from app.services.universal_file_intelligence import parse_universal_file


_MAX_ARCHIVE_ENTRIES = 1_000
_MAX_ARCHIVE_UNCOMPRESSED_SIZE = 50 * 1024 * 1024
_MAX_WORKBOOK_ROWS = 100_000
_MAX_WORKBOOK_COLUMNS = 500
_MAX_WORKBOOK_SHEETS = 100


def _validate_office_file(
    filename: str,
    content: bytes,
) -> list[str] | None:
    extension = Path(filename).suffix.casefold()
    if extension not in {".xlsx", ".docx"}:
        return None
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > _MAX_ARCHIVE_ENTRIES or sum(
                item.file_size for item in entries
            ) > _MAX_ARCHIVE_UNCOMPRESSED_SIZE:
                raise ValueError("Tệp Office vượt quá giới hạn giải nén cho phép.")
            if any(item.flag_bits & 0x1 for item in entries):
                raise ValueError("Không hỗ trợ tệp Office được mã hóa.")
    except (OSError, zipfile.BadZipFile) as error:
        raise ValueError("Tệp Office không hợp lệ.") from error
    if extension != ".xlsx":
        return None
    try:
        workbook = load_workbook(BytesIO(content), read_only=True, data_only=True)
    except (InvalidFileException, KeyError, OSError, ValueError) as error:
        raise ValueError("Workbook Excel không hợp lệ.") from error
    try:
        sheet_names = list(workbook.sheetnames)
        sheet_count = len(sheet_names)
        if sheet_count > _MAX_WORKBOOK_SHEETS:
            raise ValueError("Workbook vượt quá giới hạn số worksheet.")
        if any(
            (worksheet.max_row or 0) > _MAX_WORKBOOK_ROWS
            or (worksheet.max_column or 0) > _MAX_WORKBOOK_COLUMNS
            for worksheet in workbook.worksheets
        ):
            raise ValueError("Workbook vượt quá giới hạn dòng hoặc cột.")
        return sheet_names
    finally:
        workbook.close()


def profile_file(filename: str, content: bytes) -> dict[str, Any]:
    if not content:
        raise ValueError("File tải lên đang trống.")
    sheet_names = _validate_office_file(filename, content)
    parsed = parse_universal_file(filename, content)
    tables = parsed["document_structure"]["tables"]
    structure = detect_structure(parsed, sheet_names=sheet_names)
    records = [
        {
            key: value
            for key, value in record.items()
            if not str(key).startswith("_source_")
        }
        for frame in parsed["frames"]
        for record in frame["records"]
    ]
    records_by_table = {
        int(frame["table_index"]): [
            {
                key: value
                for key, value in record.items()
                if not str(key).startswith("_source_")
            }
            for record in frame["records"]
        ]
        for frame in parsed["frames"]
    }
    dataframe = pd.DataFrame(records)
    if "source_filename" not in dataframe.attrs:
        dataframe.attrs["source_filename"] = Path(filename).name
    hardware_profile = profile_hardware_dataframe(dataframe)
    temporal = detect_temporal(tables, records)
    table_semantics = map_sheet_columns(Path(filename).stem, dataframe.columns)
    mapped_semantics = [
        item
        for item in table_semantics
        if item["mapping_method"] != "unresolved"
    ]
    if mapped_semantics:
        existing_mapping = dict(hardware_profile["column_mapping"])
        for item in mapped_semantics:
            source = item["source_column"]
            if source not in existing_mapping:
                existing_mapping[source] = item["canonical_field"]
        known_sources = {
            item["source_column"] for item in mapped_semantics
        }
        hardware_profile["column_mapping"] = existing_mapping
        hardware_profile["column_semantics"] = [
            *hardware_profile.get("column_semantics", []),
            *mapped_semantics,
        ]
        hardware_profile["unknown_fields"] = [
            item
            for item in hardware_profile.get("unknown_fields", [])
            if item["source_column"] not in known_sources
        ]
    normalized_headers = {
        str(column).casefold().replace("-", "_").replace(" ", "_")
        for column in dataframe.columns
    }
    is_event_telemetry = {
        "event_id",
        "event_timestamp",
        "event_type",
        "metric_name",
        "metric_value",
        "metric_unit",
        "severity",
    }.issubset(normalized_headers)
    sheet_profiles = (
        classify_sheets(tables, records_by_table, sheet_names)
        if sheet_names is not None
        else []
    )
    if sheet_profiles:
        analysis_sheets = [
            item
            for item in sheet_profiles
            if item["status"] == "profiled"
            and "documentation" not in item["domains"]
        ]
        domains = sorted({
            domain
            for sheet in analysis_sheets
            for domain in sheet["domains"]
            if domain != "unclassified"
        })
        data_types = sorted({
            data_type
            for sheet in analysis_sheets
            for data_type in sheet["data_types"]
            if data_type not in {"static", "unknown"}
        })
        entities = sorted({
            entity
            for sheet in analysis_sheets
            for entity in sheet["entities"]
        })
        combined_mappings = {
            source: target
            for sheet in analysis_sheets
            for source, target in sheet["column_mapping"].items()
        }
        semantic_fields = [
            {
                **field,
                "value_type": field["data_type"],
                "mapping_method": field["mapping_method"],
            }
            for sheet in analysis_sheets
            for field in sheet["field_mappings"]
        ]
        hardware_categories = sorted({
            category
            for sheet in analysis_sheets
            for category in sheet["hardware_categories"]
        })
        contextual_sensors = [
            sensor
            for sheet in analysis_sheets
            for sensor in sheet["recognized_sensors"]
        ]
        hardware_profile = {
            **hardware_profile,
            "column_mapping": combined_mappings,
            "column_mappings_by_sheet": {
                sheet["source_sheet"]: sheet["column_mapping"]
                for sheet in analysis_sheets
            },
            "column_semantics": semantic_fields,
            "hardware_categories": hardware_categories,
            "recognized_sensors": contextual_sensors,
            "unknown_fields": [
                {
                    **field,
                    "source_sheet": sheet["source_sheet"],
                }
                for sheet in analysis_sheets
                for field in sheet["unknown_fields"]
            ],
        }
    else:
        domains = detect_domains(parsed, hardware_profile)
        data_types = detect_data_types(
            tables,
            records,
            hardware_profile,
            has_timestamp=temporal["has_timestamp"],
        )
        entities = detect_entities(hardware_profile)
    if is_event_telemetry:
        sensor_ids = {
            str(item.get("sensor_id"))
            for item in hardware_profile.get("recognized_sensors", [])
        }
        domains = sorted({
            "hardware",
            "telemetry",
            "power_thermal",
            *(
                {"cpu"}
                if "cpu_temperature" in sensor_ids
                else set()
            ),
            *(
                {"gpu"}
                if "gpu_temperature" in sensor_ids
                else set()
            ),
            *(
                {"storage"}
                if "storage_temperature" in sensor_ids
                else set()
            ),
        })
        data_types = ["event", "telemetry", "time_series"]
        entities = sorted({
            "device",
            "event",
            "monitoring",
            "sensor",
            *(
                {"cpu"}
                if "cpu_temperature" in sensor_ids
                else set()
            ),
            *(
                {"gpu"}
                if "gpu_temperature" in sensor_ids
                else set()
            ),
            *(
                {"storage"}
                if "storage_temperature" in sensor_ids
                else set()
            ),
        })
    quality = profile_quality(tables)
    hardware_quality = hardware_profile.get("data_quality", {})
    temporal_integrity = hardware_quality.get("temporal_integrity", {})
    if temporal_integrity.get("evaluated"):
        temporal = {
            **temporal,
            "timestamped_observation_count": temporal_integrity.get(
                "timestamped_observation_count",
                0,
            ),
            "invalid_timestamp_count": temporal_integrity.get(
                "invalid_timestamp_count",
                0,
            ),
        }
    uniqueness = hardware_quality.get("uniqueness", {})
    quality["duplicate_rows"] = max(
        int(quality["duplicate_rows"]),
        int(uniqueness.get("duplicate_count", 0)),
    )
    return build_profiling_result(
        metadata=build_file_metadata(filename, content),
        structure=structure,
        domains=domains,
        data_types=data_types,
        value_types=detect_value_types(tables),
        entities=entities,
        temporal=temporal,
        quality=quality,
        units=detect_units(tables),
        hardware_profile=hardware_profile,
        sheet_profiles=sheet_profiles,
    )
