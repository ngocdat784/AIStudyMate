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
    return registry
