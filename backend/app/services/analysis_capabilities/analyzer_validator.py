from __future__ import annotations

from typing import Any

from app.services.analysis_capabilities.analyzer_contract import AnalyzerContract
from app.services.analysis_capabilities.dependency_registry import (
    available_dependencies,
    missing_dependencies,
)
from app.services.analysis_capabilities.input_requirements import (
    matched_fields,
    validate_required_fields,
)
from app.services.analysis_capabilities.output_contract import validate_output_contract


def validate_contract(contract: AnalyzerContract) -> None:
    validate_output_contract(contract.output_schema)


def assess_analyzer(
    contract: AnalyzerContract,
    profile: dict[str, Any],
    *,
    explicitly_requested: bool,
) -> dict[str, Any]:
    present_fields = matched_fields(
        contract.required_fields + contract.optional_fields,
        profile,
    )
    missing_required = validate_required_fields(
        contract.required_fields,
        present_fields,
    )
    unmet_dependencies = missing_dependencies(
        contract.dependencies,
        available_dependencies(profile),
    )
    record_count = int(profile.get("structure", {}).get("row_count", 0))
    data_types = set(profile.get("classification", {}).get("data_types", []))
    format_name = str(profile.get("file_format", "")).casefold()
    supported_formats = {
        item.casefold().lstrip(".")
        for item in contract.supported_formats
    }
    available_units = {
        str(value)
        for unit in profile.get("unit_profile", [])
        for value in (unit.get("normalized_unit"), unit.get("dimension"))
        if value
    }
    missing_units = [
        unit for unit in contract.required_units
        if unit not in available_units
    ]
    temporal_required = bool(
        contract.temporal_requirements.get("required", False)
    )
    missing_temporal = (
        temporal_required
        and not profile.get("temporal", {}).get("has_timestamp", False)
    )
    domain_present = (
        contract.domain in set(profile.get("classification", {}).get("domains", []))
        or contract.analyzer_id in set(profile.get("classification", {}).get("entities", []))
    )
    matched_data_types = (
        not contract.data_types
        or bool(data_types & set(contract.data_types))
        or bool(present_fields)
    )
    relevant_data = domain_present or bool(present_fields)

    if not contract.enabled:
        status, reason = "blocked", "analyzer_disabled"
    elif unmet_dependencies:
        status, reason = "blocked", "missing_dependencies"
    elif supported_formats and format_name not in supported_formats:
        status, reason = "not_applicable", "unsupported_format"
    elif explicitly_requested and (not relevant_data or not matched_data_types):
        status, reason = "insufficient_data", "requested_fields_or_data_type_missing"
    elif not explicitly_requested and (not relevant_data or not matched_data_types):
        status, reason = "not_applicable", "no_matching_domain_or_data_type"
    elif record_count < contract.minimum_records:
        status, reason = "insufficient_data", "minimum_records_not_met"
    elif missing_required:
        status, reason = "insufficient_data", "required_fields_missing"
    elif missing_units:
        status, reason = "insufficient_data", "required_units_missing"
    elif missing_temporal:
        status, reason = "insufficient_data", "timestamp_requirement_missing"
    elif not present_fields:
        status, reason = (
            ("insufficient_data", "requested_fields_missing")
            if explicitly_requested
            else ("not_applicable", "no_supported_fields_present")
        )
    else:
        status, reason = "selected", "contract_requirements_satisfied"

    return {
        "analyzer_id": contract.analyzer_id,
        "status": status,
        "reason": reason,
        "matched_fields": present_fields,
        "missing_fields": missing_required,
        "missing_units": missing_units,
        "missing_temporal_requirement": missing_temporal,
        "missing_dependencies": unmet_dependencies,
        "analyzer_version": contract.version,
    }
