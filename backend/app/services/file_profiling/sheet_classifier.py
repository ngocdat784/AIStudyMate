from __future__ import annotations

from typing import Any

import pandas as pd

from app.services.file_profiling.data_type_detector import detect_data_types
from app.services.file_profiling.domain_detector import detect_table_domains
from app.services.file_profiling.entity_detector import detect_entities
from app.services.file_profiling.temporal_detector import detect_temporal
from app.services.hardware_knowledge_base import profile_hardware_dataframe


def classify_sheets(
    tables: list[dict[str, Any]],
    records_by_table: dict[int, list[dict[str, Any]]],
    sheet_names: list[str],
) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = {
        sheet_name: []
        for sheet_name in sheet_names
    }
    for table in tables:
        sheet_name = table.get("source_sheet")
        if sheet_name:
            grouped.setdefault(str(sheet_name), []).append(table)

    profiles = []
    for sheet_name, sheet_tables in grouped.items():
        table_profiles = []
        domains: set[str] = set()
        data_types: set[str] = set()
        entities: set[str] = set()
        row_count = 0
        for table in sheet_tables:
            records = records_by_table.get(int(table["table_index"]), [])
            dataframe = pd.DataFrame(records)
            hardware_profile = profile_hardware_dataframe(dataframe)
            temporal = detect_temporal([table], records)
            table_domains = detect_table_domains(table, hardware_profile)
            table_data_types = detect_data_types(
                [table],
                records,
                hardware_profile,
                has_timestamp=temporal["has_timestamp"],
            )
            table_entities = detect_entities(hardware_profile)
            domains.update(table_domains)
            data_types.update(table_data_types)
            entities.update(table_entities)
            row_count += int(table["row_count"])
            table_profiles.append({
                "table_index": table["table_index"],
                "row_count": table["row_count"],
                "column_count": table["column_count"],
                "headers": table["headers"],
                "domains": table_domains,
                "data_types": table_data_types,
                "entities": table_entities,
                "temporal": temporal,
            })
        profiles.append({
            "source_sheet": sheet_name,
            "status": "profiled" if sheet_tables else "empty",
            "row_count": row_count,
            "table_count": len(table_profiles),
            "domains": sorted(domains),
            "data_types": sorted(data_types),
            "entities": sorted(entities),
            "tables": table_profiles,
        })
    return profiles
