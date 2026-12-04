from __future__ import annotations

from typing import Any


def detect_headers(tables: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "table_index": table["table_index"],
            "header_row": table.get("header_row"),
            "headers": list(table.get("headers", [])),
        }
        for table in tables
    ]
