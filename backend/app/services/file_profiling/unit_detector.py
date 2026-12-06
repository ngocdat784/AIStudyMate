from __future__ import annotations

from typing import Any

from app.services.hardware_measurement_intelligence import unit_dimension, unit_from_header
from app.services.hardware_knowledge_base import normalize_unit_label


def detect_units(tables: list[dict[str, Any]]) -> list[dict[str, Any]]:
    units: list[dict[str, Any]] = []
    for table in tables:
        for column in table.get("columns", []):
            name = str(column.get("name", ""))
            candidates = list(column.get("units", []))
            header_unit = (
                None
                if name.casefold().endswith("_unit")
                else unit_from_header(name)
            )
            if header_unit:
                candidates.append(header_unit)
            for candidate in dict.fromkeys(str(item) for item in candidates):
                try:
                    normalized = normalize_unit_label(candidate)
                except ValueError:
                    normalized = None
                units.append({
                    "column": name,
                    "raw_unit": candidate,
                    "normalized_unit": normalized,
                    "dimension": unit_dimension(candidate),
                    "source_sheet": table.get("source_sheet"),
                    "mapping_method": (
                        "header_suffix" if candidate == header_unit
                        else "table_metadata"
                    ),
                    "evidence": {
                        "header": name,
                        "source_sheet": table.get("source_sheet"),
                    },
                })
    return units
