from __future__ import annotations

from app.services.analysis_capabilities.analyzer_contract import AnalyzerContract
from app.services.analysis_capabilities.capability_registry import CapabilityRegistry
from app.services.specialized_hardware_analyzers import (
    get_specialized_analyzer_contract_sources,
)


_SUPPORTED_FORMATS = (
    "csv", "xlsx", "json", "xml", "txt", "log", "html", "htm",
    "pdf", "docx", "parquet", "prom", "metrics", "openmetrics",
)


def load_default_registry() -> CapabilityRegistry:
    registry = CapabilityRegistry()
    for source in get_specialized_analyzer_contract_sources():
        analyzer_id = source["analyzer_id"]
        analyzer_types = ("inventory", "snapshot", "static", "telemetry", "time_series", "benchmark")
        temporal_requirements = {"required": False}
        if analyzer_id == "performance":
            analyzer_types = ("benchmark", "telemetry", "time_series")
            temporal_requirements = {"required": False, "recommended": True}
        registry.register(AnalyzerContract(
            analyzer_id=analyzer_id,
            domain="hardware",
            data_types=analyzer_types,
            required_fields=(),
            optional_fields=tuple(source["fields"]),
            minimum_records=1,
            supported_formats=_SUPPORTED_FORMATS,
            required_units=tuple(source.get("required_units", ())),
            temporal_requirements=temporal_requirements,
            dependencies=(),
            output_schema=source["output_schema"],
            version=source["version"],
        ))
    for analyzer_id, domain, data_types, required_fields, optional_fields in (
        (
            "production",
            "production",
            ("production", "time_series"),
            ("production_count",),
            ("production_target", "production_date", "production_line"),
        ),
        (
            "quality",
            "quality",
            ("inspection_records",),
            ("defect_count",),
            ("defect_type", "inspection_date", "severity"),
        ),
    ):
        registry.register(AnalyzerContract(
            analyzer_id=analyzer_id,
            domain=domain,
            data_types=data_types,
            required_fields=required_fields,
            optional_fields=optional_fields,
            minimum_records=1,
            supported_formats=_SUPPORTED_FORMATS,
            output_schema={
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "$id": f"https://hardwareai.local/schemas/{analyzer_id}-output-1.0.json",
                "type": "object",
            },
            version="1.0.0",
        ))
    return registry
