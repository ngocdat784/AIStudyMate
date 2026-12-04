from __future__ import annotations

from typing import Any

from app.services.file_profiling.header_detector import detect_headers


def detect_structure(
    parsed: dict[str, Any],
    *,
    sheet_names: list[str] | None = None,
) -> dict[str, Any]:
    tables = parsed["document_structure"]["tables"]
    table_sheet_names = {
        str(table["source_sheet"])
        for table in tables
        if table.get("source_sheet")
    }
    return {
        "type": parsed["document_structure"]["type"],
        "row_count": sum(int(table["row_count"]) for table in tables),
        "column_count": int(parsed["column_count"]),
        "sheet_count": (
            len(sheet_names)
            if sheet_names is not None
            else 1 if parsed["extension"] == ".csv" else 0
        ),
        "empty_sheets": (
            [
                sheet_name
                for sheet_name in sheet_names
                if sheet_name not in table_sheet_names
            ]
            if sheet_names is not None
            else []
        ),
        "table_count": len(tables),
        "tables": tables,
        "headers": detect_headers(tables),
    }
