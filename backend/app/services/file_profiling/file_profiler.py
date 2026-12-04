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
    hardware_profile = profile_hardware_dataframe(dataframe)
    temporal = detect_temporal(tables, records)
    return build_profiling_result(
        metadata=build_file_metadata(filename, content),
        structure=structure,
        domains=detect_domains(parsed, hardware_profile),
        data_types=detect_data_types(
            tables,
            records,
            hardware_profile,
            has_timestamp=temporal["has_timestamp"],
        ),
        value_types=detect_value_types(tables),
        entities=detect_entities(hardware_profile),
        temporal=temporal,
        quality=profile_quality(tables),
        units=detect_units(tables),
        hardware_profile=hardware_profile,
        sheet_profiles=(
            classify_sheets(tables, records_by_table, sheet_names)
            if sheet_names is not None
            else []
        ),
    )
