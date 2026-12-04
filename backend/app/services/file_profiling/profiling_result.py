from __future__ import annotations

from typing import Any
from uuid import uuid4

from app.services.hardware_knowledge_base import load_knowledge_json
from app.services.telemetry_interoperability import validate_instance_against_schema


PROFILE_SCHEMA = load_knowledge_json("schemas/file_profiling_result_schema.json")


def build_profiling_result(
    *,
    metadata: dict[str, Any],
    structure: dict[str, Any],
    domains: list[str],
    data_types: list[str],
    value_types: list[str],
    entities: list[str],
    temporal: dict[str, Any],
    quality: dict[str, Any],
    units: list[dict[str, Any]],
    hardware_profile: dict[str, Any],
    sheet_profiles: list[dict[str, Any]],
) -> dict[str, Any]:
    result = {
        "profile_id": f"PROFILE-{uuid4().hex}",
        **metadata,
        "structure": structure,
        "classification": {
            "domains": domains,
            "data_types": data_types,
            "value_types": value_types,
            "entities": entities,
        },
        "temporal": temporal,
        "quality": quality,
        "unknown_fields": hardware_profile.get("unknown_fields", []),
        "profiling_version": "1.0.0",
        "preservation": {
            "raw_values_preserved": True,
            "source_filename": metadata["filename"],
            "original_headers_preserved": True,
        },
        "unit_profile": units,
        "hardware_profile": hardware_profile,
        "sheet_profiles": sheet_profiles,
        "schema_detection": {
            "schema_type": structure["type"],
            "table_count": structure["table_count"],
        },
    }
    validation = validate_instance_against_schema(result, PROFILE_SCHEMA)
    if not validation["valid"]:
        raise ValueError(f"File profile failed its schema: {validation['errors']}")
    return result
