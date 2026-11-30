from __future__ import annotations

import re
from typing import Any, Iterable

import pandas as pd

from app.services.hardware_knowledge_base import load_knowledge_json


HARDWARE_STANDARDS_PRIORITY = "P0"


def _normalize(value: Any) -> str:
    text = str(value).strip().lower()
    text = re.sub(r"[\s\-_/]+", " ", text)
    text = re.sub(r"[^a-z0-9\u00c0-\u024f ]", "", text)
    return text


def _header_key(value: Any) -> str:
    return re.sub(r"[\W]+", "_", str(value).strip().casefold()).strip("_")


_LOW_CONFIDENCE_ALIASES = {
    "ACPI": {"temperature", "battery", "device status", "power profile"},
    "REDFISH": {
        "server", "chassis status", "fan", "psu", "power supply",
        "bmc", "baseboard management controller",
    },
    "IPMI": {
        "sensor reading", "fan speed", "voltage", "temperature sensor",
        "bmc status",
    },
}


def _standards() -> list[dict[str, Any]]:
    data = load_knowledge_json("metadata/standards.json")
    standards = data.get("standards")
    sources_data = load_knowledge_json("metadata/sources.json")
    sources = {
        source["id"]: source
        for source in sources_data.get("sources", [])
        if isinstance(source, dict) and isinstance(source.get("id"), str)
    }
    if not isinstance(standards, list):
        raise ValueError("Standards metadata must contain a standards list.")
    resolved: list[dict[str, Any]] = []
    for standard in standards:
        if not isinstance(standard, dict):
            raise ValueError("Each standards metadata item must be an object.")
        source = sources.get(standard.get("source_id"))
        if source is None:
            raise ValueError(
                f"Missing source metadata for standard {standard.get('id')}."
            )
        resolved.append({**standard, "source": source})
    return resolved


def get_hardware_standards_pack() -> dict[str, Any]:
    standards = []
    for standard in _standards():
        standards.append({
            "id": standard["id"],
            "name": standard["name"],
            "full_name": standard["full_name"],
            "priority": HARDWARE_STANDARDS_PRIORITY,
            "domains": standard["domains"],
            "attributes": standard["attributes"],
            "source": {
                "name": standard["source"]["name"],
                "url": standard["source"]["url"],
                "status": standard["source"]["status"],
                "version": standard["source"].get("version"),
            },
        })
    licenses = load_knowledge_json("metadata/licenses.json")
    sources = load_knowledge_json("metadata/sources.json")
    return {
        "pack_id": "hardware-standards-p0",
        "pack_name": "Hardware Standards & Knowledge Pack",
        "priority": HARDWARE_STANDARDS_PRIORITY,
        "knowledge_base_version": load_knowledge_json(
            "metadata/versions.json"
        )["pack_version"],
        "standards": standards,
        "sources": sources["sources"],
        "license_review": licenses,
    }


def detect_hardware_standards(
    dataframe: pd.DataFrame | None = None,
    *,
    text: str | Iterable[str] | None = None,
    structural_only: bool = False,
) -> dict[str, Any]:
    candidates: list[str] = []
    evidence_by_id: dict[str, list[dict[str, Any]]] = {}
    if dataframe is not None:
        candidates.extend(str(column) for column in dataframe.columns)
        context = [text] if isinstance(text, str) else list(text or [])
        evidence_by_id = _detect_structural_signatures(dataframe, context)
    if text is not None:
        candidates.extend([text] if isinstance(text, str) else text)

    normalized_candidates = [_normalize(candidate) for candidate in candidates]
    detected: list[dict[str, Any]] = []

    for standard in _standards():
        evidence = evidence_by_id.get(str(standard["id"]), [])
        matched_aliases = sorted({
            alias
            for alias in standard["aliases"]
            if alias.casefold() not in _LOW_CONFIDENCE_ALIASES.get(
                str(standard["id"]), set()
            )
            if any(
                re.search(
                    rf"(?<![a-z0-9]){re.escape(_normalize(alias))}(?![a-z0-9])",
                    candidate,
                )
                for candidate in normalized_candidates
            )
        })
        if structural_only:
            matched_aliases = []
        if matched_aliases and not evidence:
            evidence = [{
                "basis": "explicit_alias",
                "matched_fields": [],
                "matched_values": matched_aliases,
            }]
        if not evidence and not matched_aliases:
            continue
        detected.append({
            "id": standard["id"],
            "name": standard["name"],
            "full_name": standard["full_name"],
            "matched_aliases": matched_aliases,
            "evidence": evidence,
            "priority": HARDWARE_STANDARDS_PRIORITY,
            "domains": standard["domains"],
            "attributes": standard["attributes"],
            "source": {
                "name": standard["source"]["name"],
                "url": standard["source"]["url"],
                "status": standard["source"]["status"],
                "version": standard["source"].get("version"),
            },
        })

    return {
        "pack_id": "hardware-standards-p0",
        "priority": HARDWARE_STANDARDS_PRIORITY,
        "detected_standards": detected,
        "detected_ids": [item["id"] for item in detected],
        "physical_hardware_focus": sorted({
            domain
            for item in detected
            for domain in item["domains"]
            if domain not in {
                "firmware", "boot", "configuration", "security", "bios",
                "platform initialization", "boot architecture",
            }
        }),
        "firmware_focus": sorted({
            domain
            for item in detected
            for domain in item["domains"]
            if domain in {
                "firmware", "boot", "configuration", "security", "bios",
                "platform initialization", "boot architecture",
            }
        }),
    }


def _detect_structural_signatures(
    dataframe: pd.DataFrame,
    context: Iterable[str] = (),
) -> dict[str, list[dict[str, Any]]]:
    headers = {
        re.sub(r"[\s\-_/]+", "_", _normalize(column))
        for column in dataframe.columns
    }
    columns_by_name = {
        re.sub(r"[\s\-_/]+", "_", _normalize(column)): str(column)
        for column in dataframe.columns
    }
    values_by_header: dict[str, list[str]] = {}
    raw_values_by_header: dict[str, list[str]] = {}
    for normalized, column in columns_by_name.items():
        raw_values = [
            str(value)
            for value in dataframe[column].head(100).tolist()
            if value is not None and not pd.isna(value) and str(value).strip()
        ]
        raw_values_by_header[normalized] = raw_values
        values_by_header[normalized] = [
            _normalize(value)
            for value in raw_values
        ]
    all_values = {
        value
        for values in values_by_header.values()
        for value in values
    }

    evidence: dict[str, list[dict[str, Any]]] = {}
    alias_to_target: dict[str, str] = {}
    for target, aliases in load_knowledge_json(
        "dictionaries/column_aliases.json"
    ).get("fields", {}).items():
        if not isinstance(target, str) or not isinstance(aliases, list):
            continue
        for alias in (target.removeprefix("attributes."), *aliases):
            alias_to_target[_header_key(alias)] = target
    targets_by_header: dict[str, set[str]] = {}
    for header, raw_column in columns_by_name.items():
        target = alias_to_target.get(_header_key(raw_column))
        if target:
            targets_by_header.setdefault(target, set()).add(header)

    def fields_for_prefix(prefix: str) -> set[str]:
        return {
            field
            for target, source_headers in targets_by_header.items()
            if target.startswith(prefix)
            for field in source_headers
        }

    def add(
        standard_id: str,
        required_fields: set[str],
        *,
        matched_values: set[str] | None = None,
    ) -> None:
        normalized_fields = headers & required_fields
        matched_fields = sorted(
            columns_by_name.get(field, field)
            for field in normalized_fields
        )
        matched_fields.extend(sorted(
            raw_column
            for target, source_headers in targets_by_header.items()
            if any(
                field in required_fields
                for field in source_headers
            )
            for raw_column in (
                columns_by_name.get(header, header)
                for header in source_headers
            )
            if raw_column not in matched_fields
        ))
        evidence.setdefault(standard_id, []).append({
            "basis": "structural_signature",
            "matched_fields": sorted(set(matched_fields)),
            "matched_values": sorted(matched_values or set()),
        })

    context_text = " ".join(_normalize(value) for value in context)
    context_patterns = {
        "PCI": r"\bpci\b",
        "PCIE": r"\bpcie\b|\bpci express\b",
        "PCIE_CEM": r"\bpcie cem\b|\badd in card\b",
        "PCIE_M2": r"\bm\s*2\b|\bm2\b",
        "USB": r"\busb\b",
        "THUNDERBOLT": r"\bthunderbolt\b",
        "SATA": r"\bsata\b",
        "SAS": r"\bsas\b",
        "NVME": r"\bnvme\b(?!\s*mi)",
        "NVME_MI": r"\bnvme\s*mi\b|\bnvme management\b",
        "SD": r"\bsd card\b|\bsecure digital\b",
        "SDIO": r"\bsdio\b",
    }
    for standard_id, pattern in context_patterns.items():
        if re.search(pattern, context_text):
            evidence.setdefault(standard_id, []).append({
                "basis": "worksheet_name",
                "matched_fields": [],
                "matched_values": [context_text],
            })

    smbios_fields = {"smbios_structure_type", "structure_name", "structure_type"}
    smbios_types = set(values_by_header.get("smbios_structure_type", []))
    if len(headers & smbios_fields) >= 2 or (
        "smbios_structure_type" in headers
        and "handle" in headers
    ):
        add(
            "SMBIOS",
            smbios_fields | {"handle"},
            matched_values=smbios_types,
        )

    if "smbios_structure_type" in headers and "handle" in headers:
        add(
            "DMI",
            {"smbios_structure_type", "handle", "structure_name"},
            matched_values=smbios_types,
        )

    uefi_fields = {
        "variable_name", "vendor_guid", "value_raw", "attributes",
        "boot_related",
    }
    uefi_values = {
        value for value in all_values
        if value in {"bootorder", "secureboot", "setupmode", "firmwarevendor"}
    }
    if len(headers & uefi_fields) >= 2 or (
        "variable_name" in headers and len(uefi_values) >= 2
    ):
        add("UEFI", uefi_fields, matched_values=uefi_values)

    acpi_fields = {
        "acpi_object_path", "object_type", "hardware_id", "compatible_ids",
        "resource_type", "power_state",
    }
    acpi_paths = {
        value for value in raw_values_by_header.get("acpi_object_path", [])
        if re.search(r"(?:^|\\)_SB(?:\.|$)|(?:^|\\)_PR(?:\.|$)", value, re.I)
    }
    if (
        "acpi_object_path" in headers
        or (
            "hardware_id" in headers
            and bool(headers & {"object_type", "compatible_ids"})
        )
        or acpi_paths
    ):
        add("ACPI", acpi_fields, matched_values=acpi_paths)

    cim_fields = {
        "cim_namespace", "cim_class", "property_name", "property_value",
        "data_type",
    }
    if len(headers & cim_fields) >= 3:
        add("CIM", cim_fields)

    redfish_fields = {
        "resource_uri", "resource_type", "member_id", "reading_type",
        "reading", "reading_units", "status_health", "status_state",
    }
    if "resource_uri" in headers and len(headers & redfish_fields) >= 3:
        add("REDFISH", redfish_fields)

    ipmi_fields = {
        "sensor_number", "sensor_type", "reading_value", "lower_critical",
        "upper_critical", "event_status", "sensor_owner",
    }
    if (
        "sensor_number" in headers
        and "sensor_type" in headers
        and len(headers & ipmi_fields) >= 4
    ):
        add("IPMI", ipmi_fields)

    pci_fields = {
        "pci_vendor_id", "pci_device_id", "pci_class_code",
        "pci_subsystem_vendor_id", "pci_subsystem_device_id",
        "pci_bdf", "pci_address", "bus_device_function",
    }
    pci_semantic_fields = fields_for_prefix("attributes.pci.")
    generic_identifier_fields = {
        header
        for target, source_headers in targets_by_header.items()
        if target in {
            "attributes.hardware.identifiers.vendor_id",
            "attributes.hardware.identifiers.device_id",
        }
        for header in source_headers
    }
    if (
        len(headers & pci_fields) >= 2
        or bool(pci_semantic_fields)
        or (
            bool(headers & {"pci_address", "pci_bdf", "bus_device_function"})
            and bool(generic_identifier_fields)
        )
    ):
        add("PCI", pci_fields | pci_semantic_fields | generic_identifier_fields)

    pcie_fields = {
        "pcie_generation", "pcie_version", "pcie_link_speed",
        "pcie_lane_width", "pcie_link_width", "negotiated_pcie_link_speed",
        "negotiated_pcie_link_width", "pcie_capability",
    }
    pcie_semantic_fields = (
        fields_for_prefix("attributes.pcie.generation")
        | fields_for_prefix("attributes.pcie.link_speed")
        | fields_for_prefix("attributes.pcie.lane_width")
        | fields_for_prefix("attributes.pcie.max_lane_width")
        | fields_for_prefix("attributes.pcie.negotiated_lane_width")
    )
    if headers & pcie_fields or pcie_semantic_fields:
        add("PCIE", pcie_fields | pcie_semantic_fields)

    pcie_cem_fields = {
        "pcie_cem_revision", "cem_revision", "pcie_card_form_factor",
        "pcie_card_length_mm", "pcie_card_height_mm", "pcie_card_width_mm",
        "add_in_card_form_factor", "pcie_edge_connector",
        "card_edge_connector", "pcie_auxiliary_power_connector",
        "add_in_card_auxiliary_power_connector",
    }
    pcie_cem_semantic_fields = fields_for_prefix("attributes.pcie.cem.")
    if (
        "pcie_cem_revision" in headers
        or bool(headers & {
            "pcie_card_form_factor", "pcie_card_length_mm",
            "pcie_card_height_mm", "pcie_card_width_mm",
            "pcie_edge_connector",
        })
        or pcie_cem_semantic_fields
    ):
        add("PCIE_CEM", pcie_cem_fields | pcie_cem_semantic_fields)

    pcie_m2_fields = {
        "m2_key", "m2_keying", "m2_form_factor", "m2_socket",
        "m2_socket_id", "m2_protocol", "m2_interface_protocol",
    }
    pcie_m2_semantic_fields = fields_for_prefix("attributes.pcie.m2.")
    if headers & pcie_m2_fields or pcie_m2_semantic_fields:
        add("PCIE_M2", pcie_m2_fields | pcie_m2_semantic_fields)

    usb_fields = {
        "usb_vendor_id", "usb_product_id", "usb_device_id",
        "usb_version", "usb_specification", "usb_spec", "bcdusb",
        "usb_class", "usb_device_class", "bdeviceclass",
        "usb_port", "usb_port_number", "usb_speed", "usb_link_speed",
        "usb_data_rate",
    }
    usb_semantic_fields = fields_for_prefix("attributes.usb.")
    if headers & usb_fields or usb_semantic_fields:
        usb_version_fields = {
            "usb_version", "usb_specification", "usb_spec", "bcdusb"
        }
        usb_versions = {
            value
            for field in usb_version_fields
            for value in raw_values_by_header.get(field, [])
            if re.search(r"\busb\s*(?:2(?:\.0)?|3(?:\.[0-9])?|4)\b", value, re.I)
        }
        add(
            "USB",
            usb_fields | usb_semantic_fields,
            matched_values=usb_versions,
        )

    thunderbolt_fields = {
        "thunderbolt_generation", "thunderbolt_version",
        "thunderbolt_controller", "thunderbolt_controller_id",
        "thunderbolt_port", "thunderbolt_port_number",
        "thunderbolt_link_speed",
    }
    thunderbolt_semantic_fields = fields_for_prefix("attributes.thunderbolt.")
    if headers & thunderbolt_fields or thunderbolt_semantic_fields:
        add("THUNDERBOLT", thunderbolt_fields | thunderbolt_semantic_fields)

    sata_fields = {
        "sata_revision", "sata_version", "sata_port",
        "sata_port_number", "sata_link_speed", "sata_interface",
        "sata_device_model", "sata_device",
    }
    sata_semantic_fields = fields_for_prefix("attributes.sata.")
    if headers & sata_fields or sata_semantic_fields:
        add("SATA", sata_fields | sata_semantic_fields)

    sas_fields = {
        "sas_address", "sas_wwn", "sas_worldwide_name", "sas_phy",
        "sas_phy_identifier", "sas_link_rate", "negotiated_sas_link_rate",
        "sas_expander", "sas_expander_id",
    }
    sas_semantic_fields = fields_for_prefix("attributes.sas.")
    if headers & sas_fields or sas_semantic_fields:
        add("SAS", sas_fields | sas_semantic_fields)

    nvme_fields = {
        "nvme_controller_id", "nvme_namespace_id", "nvme_nqn",
        "nvme_qualified_name", "nvme_firmware_revision", "nvme_firmware",
        "nvme_version", "nvme_model", "nvme_serial_number",
        "nvme_capacity", "nvme_smart_log",
    }
    nvme_semantic_fields = fields_for_prefix("attributes.nvme.")
    nvme_semantic_fields = {
        field for field in nvme_semantic_fields
        if field not in fields_for_prefix("attributes.nvme.mi.")
    }
    if headers & nvme_fields or nvme_semantic_fields:
        add("NVME", nvme_fields | nvme_semantic_fields)

    nvme_mi_fields = {
        "nvme_mi_version", "nvme_mi_endpoint", "nvme_mi_transport",
        "nvme_management_endpoint", "nvme_management_transport",
        "nvme_mi_mctp_endpoint_id", "nvme_mctp_endpoint_id",
    }
    nvme_mi_semantic_fields = fields_for_prefix("attributes.nvme.mi.")
    if headers & nvme_mi_fields or nvme_mi_semantic_fields:
        add("NVME_MI", nvme_mi_fields | nvme_mi_semantic_fields)

    sd_fields = {
        "sd_card_type", "sd_memory_card_type", "sd_bus_width",
        "sd_speed_class", "sd_card_speed_class", "sd_cid",
        "sd_card_cid", "sd_csd", "sd_card_csd", "sd_card_capacity",
    }
    sd_semantic_fields = fields_for_prefix("attributes.sd.")
    if headers & sd_fields or sd_semantic_fields:
        add("SD", sd_fields | sd_semantic_fields)

    sdio_fields = {
        "sdio_function_count", "sdio_function_number",
        "sdio_function_index", "sdio_bus_width", "sdio_interface",
    }
    sdio_semantic_fields = fields_for_prefix("attributes.sdio.")
    if headers & sdio_fields or sdio_semantic_fields:
        add("SDIO", sdio_fields | sdio_semantic_fields)

    phase_column = columns_by_name.get("phase")
    phases = set()
    if phase_column:
        phases = {
            _normalize(value).upper()
            for value in dataframe[phase_column].head(200).tolist()
            if value is not None and not pd.isna(value)
        } & {"SEC", "PEI", "DXE", "BDS", "RT"}
    if len(phases) >= 2:
        add("UEFI_PI", {"phase", "component", "responsibility"}, matched_values=phases)

    return evidence
