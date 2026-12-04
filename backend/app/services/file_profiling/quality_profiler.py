from __future__ import annotations

from typing import Any


def profile_quality(tables: list[dict[str, Any]]) -> dict[str, Any]:
    missing_values = sum(
        int(column.get("missing_values", 0))
        for table in tables
        for column in table.get("columns", [])
    )
    duplicate_rows = sum(int(table.get("duplicate_rows", 0)) for table in tables)
    status = "valid" if tables else "invalid"
    if missing_values or duplicate_rows:
        status = "warning"
    return {
        "status": status,
        "missing_values": missing_values,
        "duplicate_rows": duplicate_rows,
        "details": [],
    }
