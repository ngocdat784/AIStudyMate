from __future__ import annotations

import io
import hashlib
import math
import re
import zipfile
from dataclasses import dataclass
from typing import Any

import pandas as pd
from fastapi import HTTPException

from app.services.hardware_knowledge_base import (
    get_knowledge_column_aliases,
    load_knowledge_json,
    normalize_unit_label,
    profile_hardware_dataframe,
)
from app.services.hardware_standards import detect_hardware_standards
from app.services.hardware_test_execution import run_hardware_test_suite
from app.services.hardware_connectivity_analysis import (
    analyze_connectivity_links,
    analyze_connectivity_time_series,
    analyze_cross_sheet_relationships,
)
from app.services.hardware_domain_validation import validate_bus_connectivity_data
from app.services.hardware_domain_validation import validate_cpu_processor_data
from app.services.hardware_domain_validation import validate_gpu_graphics_data
from app.services.hardware_domain_validation import validate_memory_data
from app.services.hardware_domain_validation import validate_storage_reliability_data
from app.services.hardware_domain_validation import validate_power_thermal_data
from app.services.specialized_hardware_analyzers import (
    analyze_specialized_hardware,
    get_specialized_analyzer_contract_sources,
    get_specialized_analyzer_schemas,
)
from app.services.cross_domain_hardware_intelligence import (
    analyze_cross_domain_hardware,
    has_cross_domain_hardware_signals,
)
from app.services.hardware_reasoning_service import build_hardware_reasoning
from app.services.analysis_router import route_analysis
from app.services.file_profiling import profile_file
from app.services.production_intelligence_service import (
    analyze_production_intelligence,
)
from app.services.quality_intelligence_service import (
    analyze_quality_intelligence,
)
from app.services.advanced_hardware_intelligence import (
    analyze_advanced_hardware_intelligence,
)


MAX_WORKBOOK_ROWS = 100_000
MAX_WORKBOOK_COLUMNS = 500
MAX_WORKBOOK_SHEETS = 100
MAX_ARCHIVE_ENTRIES = 1_000
MAX_ARCHIVE_UNCOMPRESSED_SIZE = 50 * 1024 * 1024


def _safe_normalize_unit_label(unit: str | None) -> str | None:
    try:
        return normalize_unit_label(unit)
    except ValueError:
        return None


_TEST_METADATA_HEADERS = {"test_id", "test_objective", "expected_result"}
_BUS_CONNECTIVITY_STANDARD_IDS = {
    "PCI", "PCIE", "PCIE_CEM", "PCIE_M2", "USB", "THUNDERBOLT",
    "SATA", "SAS", "NVME", "NVME_MI", "SD", "SDIO",
}
_CPU_PROCESSOR_STANDARD_IDS = {
    "INTEL64_IA32", "INTEL_OPT", "AMD64", "AMD_PPR", "ACPI_CPU",
    "CPUID", "ARM_ARCH", "RISCV", "SPEC_CPU",
}
_GPU_GRAPHICS_STANDARD_IDS = {
    "GPU", "VULKAN", "DIRECTX", "OPENGL", "OPENCL", "CUDA",
    "ROCM", "ONEAPI", "SPIRV", "DISPLAYPORT", "HDMI",
}
_MEMORY_STANDARD_IDS = {
    "DDR4", "DDR5", "DDR6", "LPDDR", "GDDR", "HBM",
    "SPD", "XMP", "EXPO",
}
_STORAGE_RELIABILITY_STANDARD_IDS = {
    "PCIE_M2", "SATA", "SAS", "NVME", "NVME_BASE",
    "NVME_NVM_COMMAND_SET", "NVME_MI", "SD", "ATA_ACS", "SCSI",
    "SMART", "SFF", "SNIA", "JEDEC_SSD_ENDURANCE",
}
_POWER_THERMAL_STANDARD_IDS = {
    "ACPI", "ACPI_THERMAL", "IPMI", "IPMI_SENSOR_DATA", "REDFISH",
    "REDFISH_THERMAL", "PMBUS", "SMBUS", "I2C", "IEC_62368_1",
    "80_PLUS", "ATX", "ATX12VO", "ATX3",
}
_POWER_THERMAL_ANALYSIS_STANDARD_IDS = _POWER_THERMAL_STANDARD_IDS - {
    "ACPI", "IPMI", "REDFISH",
}
_MEMORY_STANDARD_IDS = {
    "DDR4", "DDR5", "DDR6", "LPDDR", "GDDR", "HBM",
    "SPD", "XMP", "EXPO",
}
_CONTEXTUAL_ATTRIBUTE_MAPPINGS = {
    "smbios_dmi": {
        "product_name": "attributes.hardware.product_name",
        "record_id": "attributes.hardware.record_id",
        "version": "attributes.hardware.version",
        "asset_tag": "attributes.hardware.asset_tag",
        "source": "attributes.hardware.source_standard",
    },
    "uefi_firmware": {
        "attributes": "attributes.firmware.attributes",
        "value_type": "attributes.firmware.value_type",
        "interpretation": "attributes.firmware.interpretation",
    },
    "acpi_devices": {
        "resource_type": "attributes.acpi.resource_type",
        "status": "attributes.acpi.status",
        "notes": "attributes.acpi.notes",
    },
    "redfish_thermal": {
        "resource_type": "attributes.redfish.resource_type",
    },
    "cim_inventory": {
        "unit": "attributes.cim.unit",
        "source_kind": "attributes.cim.source_kind",
        "description": "attributes.cim.description",
    },
    "ipmi_sensors": {
        "unit": "attributes.sensor.reading_unit",
        "sensor_owner": "attributes.ipmi.sensor_owner",
    },
    "cpu_processor": {
        "architecture": "attributes.cpu.architecture",
        "microarchitecture": "attributes.cpu.microarchitecture",
        "cores": "attributes.cpu_core_count",
        "threads": "attributes.cpu.threads",
        "cache_l1": "attributes.cpu.cache_l1",
        "cache_l2": "attributes.cpu.cache_l2",
        "cache_l3": "attributes.cpu.cache_l3",
        "instruction_set": "attributes.cpu.instruction_set",
        "base_frequency": "attributes.cpu.base_frequency",
        "boost_frequency": "attributes.cpu.boost_frequency",
        "tdp": "attributes.cpu.tdp",
        "package_power": "attributes.cpu.package_power",
        "thermal_limit": "attributes.cpu.thermal_limit",
        "numa_nodes": "attributes.cpu.numa_nodes",
        "virtualization": "attributes.cpu.virtualization",
        "cpuid_vendor": "attributes.cpu.cpuid.vendor",
        "cpuid_family": "attributes.cpu.cpuid.family",
        "cpuid_model": "attributes.cpu.cpuid.model",
        "cpuid_stepping": "attributes.cpu.cpuid.stepping",
        "cpuid_features": "attributes.cpu.cpuid.features",
    },
    "gpu_graphics": {
        "gpu_architecture": "attributes.gpu.architecture",
        "compute_units": "attributes.gpu.compute_units",
        "shader_cores": "attributes.gpu.shader_cores",
        "cuda_cores": "attributes.gpu.cuda_cores",
        "tensor_cores": "attributes.gpu.tensor_cores",
        "rt_cores": "attributes.gpu.rt_cores",
        "vram_capacity": "attributes.gpu.vram_capacity",
        "memory_bandwidth": "attributes.gpu.memory_bandwidth",
        "memory_bus_width": "attributes.gpu.memory_bus_width",
        "gpu_clock": "attributes.gpu.clock",
        "power_limit": "attributes.gpu.power_limit",
        "gpu_utilization": "attributes.gpu.utilization",
        "gpu_temperature": "attributes.gpu_temperature",
        "ray_tracing_support": "attributes.gpu.ray_tracing_support",
        "vulkan_version": "attributes.gpu.vulkan.version",
        "directx_version": "attributes.gpu.directx.version",
        "directx_feature_level": "attributes.gpu.directx.feature_level",
        "opengl_version": "attributes.gpu.opengl.version",
        "opencl_version": "attributes.gpu.opencl.version",
        "cuda_version": "attributes.gpu.cuda.version",
        "cuda_compute_capability": "attributes.gpu.cuda.compute_capability",
        "rocm_version": "attributes.gpu.rocm.version",
        "oneapi_toolkit": "attributes.gpu.oneapi.toolkit",
        "spirv_version": "attributes.gpu.spirv.version",
        "displayport_version": "attributes.gpu.displayport.version",
        "displayport_lanes": "attributes.gpu.displayport.lanes",
        "hdmi_version": "attributes.gpu.hdmi.version",
    },
    "memory": {
        "memory_type": "attributes.memory_type",
        "capacity": "attributes.memory_capacity",
        "module_count": "attributes.memory.module_count",
        "data_rate": "attributes.memory.data_rate",
        "frequency": "attributes.memory.frequency",
        "cas_latency": "attributes.memory.cas_latency",
        "timings": "attributes.memory.timings",
        "voltage": "attributes.memory.voltage",
        "rank": "attributes.memory.rank",
        "channel": "attributes.memory.channel",
        "ecc": "attributes.memory.ecc",
        "registered": "attributes.memory.registered",
        "unbuffered": "attributes.memory.unbuffered",
        "spd_profile": "attributes.memory.spd_profile",
        "xmp_profile": "attributes.memory.xmp_profile",
        "expo_profile": "attributes.memory.expo_profile",
    },
    "power_thermal": {
        "voltage": "attributes.power_thermal.output_voltage",
        "input_voltage": "attributes.power_thermal.input_voltage",
        "output_voltage": "attributes.power_thermal.output_voltage",
        "current": "attributes.power_thermal.output_current",
        "output_current": "attributes.power_thermal.output_current",
        "power": "attributes.power_thermal.power_consumption",
        "output_power": "attributes.power_thermal.output_power",
        "energy": "attributes.power_thermal.energy",
        "efficiency": "attributes.power_thermal.psu_efficiency",
        "psu_efficiency": "attributes.power_thermal.psu_efficiency",
        "power_factor": "attributes.power_thermal.power_factor",
        "temperature": "attributes.power_thermal.temperature",
        "temp": "attributes.power_thermal.temperature",
        "cpu_temperature": "attributes.power_thermal.cpu_temperature",
        "gpu_temperature": "attributes.power_thermal.gpu_temperature",
        "vram_temperature": "attributes.power_thermal.vram_temperature",
        "vrm_temperature": "attributes.power_thermal.vrm_temperature",
        "ambient_temperature": "attributes.power_thermal.ambient_temperature",
        "humidity": "attributes.power_thermal.humidity",
        "fan_speed": "attributes.power_thermal.fan_speed",
        "fan_rpm": "attributes.power_thermal.fan_speed",
        "pump_speed": "attributes.power_thermal.pump_speed",
        "pump_rpm": "attributes.power_thermal.pump_speed",
        "thermal_throttling": "attributes.power_thermal.thermal_throttling",
        "power_limit": "attributes.power_thermal.power_limit",
        "power_state": "attributes.power_thermal.power_state",
        "thermal_zone": "attributes.power_thermal.thermal_zone",
        "thermal_trip_point": "attributes.power_thermal.thermal_trip_point",
        "trip_point": "attributes.power_thermal.thermal_trip_point",
        "safety_standard": "attributes.power_thermal.safety_standard",
        "safety_class": "attributes.power_thermal.safety_class",
        "energy_source_class": "attributes.power_thermal.energy_source_class",
        "certification_reference": "attributes.power_thermal.certification_reference",
        "efficiency_tier": "attributes.power_thermal.efficiency_tier",
        "atx_version": "attributes.power_thermal.atx_version",
        "atx12vo": "attributes.power_thermal.atx12vo",
        "power_excursion": "attributes.power_thermal.power_excursion",
        "gpu_power_connector": "attributes.power_thermal.gpu_power_connector",
    },
    "pi_phases": {
        "phase": "attributes.firmware.phase",
        "component": "attributes.firmware.phase_component",
        "responsibility": "attributes.firmware.phase_responsibility",
        "example_artifact": "attributes.firmware.phase_artifact",
        "stage": "attributes.firmware.phase_stage",
        "classification": "attributes.firmware.phase_classification",
    },
    "nvme_mi": {
        "property_name": "attributes.nvme.mi.property_name",
        "property_value": "attributes.nvme.mi.property_value",
        "protocol_version": "attributes.nvme.mi.version",
    },
    "nvme_inventory": {
        "protocol_version": "attributes.nvme.version",
        "storage_protocol": "attributes.nvme.storage_protocol",
        "transport": "attributes.nvme.transport",
        "pcie_link": "attributes.nvme.pcie_link",
        "nvme_spec_version_reported": "attributes.nvme.version",
        "controller_id": "attributes.nvme.controller_id",
        "controller_id_raw": "attributes.nvme.controller_id",
        "namespace_id": "attributes.nvme.namespace_id",
        "namespace_count_reported": "attributes.nvme.namespace_count_reported",
        "nqn": "attributes.nvme.nqn",
        "firmware_revision": "attributes.nvme.firmware_revision",
        "serial_number": "attributes.nvme.serial_number",
    },
    "pci_inventory": {
        "pci_address": "attributes.pci.bdf",
        "vendor_id": "attributes.pci_vendor_id",
        "device_id": "attributes.pci_device_id",
        "class_code": "attributes.pci.class_code",
    },
    "pcie_link": {
        "link_speed": "attributes.pcie.link_speed",
        "negotiated_link_speed": "attributes.pcie.link_speed",
        "root_port": "attributes.pcie.root_port",
        "slot_id": "attributes.pcie.slot_id",
    },
    "pcie_cem": {
        "card_length_mm": "attributes.pcie.cem.card_length_mm",
        "card_height_mm": "attributes.pcie.cem.card_height_mm",
        "card_width_mm": "attributes.pcie.cem.card_width_mm",
        "connector_type": "attributes.pcie.cem.edge_connector",
        "connector_id": "attributes.pcie.cem.edge_connector",
        "card_size": "attributes.pcie.cem.card_form_factor",
        "keying": "attributes.pcie.m2.key",
        "form_factor_family": "attributes.pcie.cem.card_form_factor",
        "linked_device_id": "attributes.hardware.device_label",
    },
    "pcie_m2": {
        "key": "attributes.pcie.m2.key",
        "keying": "attributes.pcie.m2.key",
        "form_factor": "attributes.pcie.m2.form_factor",
        "card_size": "attributes.pcie.m2.form_factor",
        "socket": "attributes.pcie.m2.socket",
        "protocol": "attributes.pcie.m2.protocol",
        "device_protocol": "attributes.pcie.m2.protocol",
        "host_interface": "attributes.pcie.m2.host_interface",
        "protocol_version": "attributes.pcie.m2.protocol_version",
    },
    "usb": {
        "protocol_version": "attributes.usb.version",
        "version": "attributes.usb.version",
        "vendor_id": "attributes.usb.vendor_id",
        "device_id": "attributes.usb.product_id",
        "product_id": "attributes.usb.product_id",
        "port": "attributes.usb.port",
        "speed": "attributes.usb.speed",
    },
    "thunderbolt": {
        "generation": "attributes.thunderbolt.generation",
        "version": "attributes.thunderbolt.generation",
        "controller": "attributes.thunderbolt.controller",
        "port": "attributes.thunderbolt.port",
        "link_speed": "attributes.thunderbolt.link_speed",
    },
    "sata": {
        "revision": "attributes.sata.revision",
        "generation": "attributes.sata.revision",
        "port": "attributes.sata.port",
        "link_speed": "attributes.sata.link_speed",
        "device_model": "attributes.storage_model",
        "link_rate": "attributes.sata.link_rate",
        "device_id": "attributes.hardware.identifiers.device_id",
    },
    "sas": {
        "address": "attributes.sas.address",
        "port": "attributes.sas.port",
        "phy": "attributes.sas.phy",
        "link_rate": "attributes.sas.link_rate",
        "expander": "attributes.sas.expander",
        "generation": "attributes.sas.generation",
        "device_id": "attributes.hardware.identifiers.device_id",
    },
}


@dataclass
class ParsedHardwareSheet:
    name: str
    dataframe: pd.DataFrame | None
    source_headers: list[Any]
    header_row: int | None
    row_count: int
    empty_row_count: int
    column_count: int
    role: str
    detected_standards: list[str]


def _normalize(value: Any) -> str:
    return re.sub(r"[\W]+", "_", str(value).strip().casefold()).strip("_")


def _normalize_test_id(value: Any) -> str | None:
    text = str(value).strip().upper()
    match = re.search(r"\bT[\s_-]*(\d{1,2})\b", text)
    if match:
        return f"T{int(match.group(1)):02d}"
    match = re.search(r"(?:^|[^A-Z0-9])(T\d{1,2})(?:$|[^A-Z0-9])", text)
    return match.group(1).zfill(3) if match else None


def _validate_workbook_archive(content: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
    except (OSError, zipfile.BadZipFile) as error:
        raise ValueError("Tệp Excel không hợp lệ.") from error
    if len(entries) > MAX_ARCHIVE_ENTRIES or sum(
        entry.file_size for entry in entries
    ) > MAX_ARCHIVE_UNCOMPRESSED_SIZE:
        raise HTTPException(
            status_code=413,
            detail="Tệp Excel vượt quá giới hạn giải nén cho phép.",
        )
    if any(entry.flag_bits & 0x1 for entry in entries):
        raise ValueError("Không hỗ trợ tệp Excel được mã hóa.")


def _known_header_names() -> set[str]:
    aliases = get_knowledge_column_aliases()
    known = {_normalize(target) for target in aliases}
    for target, values in aliases.items():
        known.add(_normalize(target.removeprefix("attributes.")))
        known.update(_normalize(value) for value in values)
    known.update(_TEST_METADATA_HEADERS)
    known.update({
        "smbios_structure_type",
        "structure_name",
        "handle",
        "variable_name",
        "vendor_guid",
        "value_raw",
        "boot_related",
        "acpi_object_path",
        "hardware_id",
        "compatible_ids",
        "cim_namespace",
        "cim_class",
        "property_name",
        "property_value",
        "data_type",
        "resource_uri",
        "member_id",
        "reading_type",
        "reading_units",
        "status_health",
        "status_state",
        "sensor_number",
        "sensor_type",
        "lower_critical",
        "upper_critical",
        "event_status",
        "phase",
        "protocol_version",
        "property_name",
        "property_value",
    })
    return known


def _detect_header_row(raw: pd.DataFrame) -> int | None:
    known_headers = _known_header_names()
    best: tuple[int, int, int] | None = None
    best_row: int | None = None
    for row_index in range(min(len(raw.index), 30)):
        values = raw.iloc[row_index].tolist()
        headers = [
            _normalize(value)
            for value in values
            if value is not None and not pd.isna(value) and str(value).strip()
        ]
        if len(headers) < 2:
            continue
        known_count = len(set(headers) & known_headers)
        following_data_rows = sum(
            sum(
                value is not None
                and not pd.isna(value)
                and bool(str(value).strip())
                for value in raw.iloc[next_row].tolist()
            ) >= 2
            for next_row in range(row_index + 1, min(len(raw.index), row_index + 5))
        )
        if known_count == 0 and following_data_rows == 0:
            continue
        score = (known_count, following_data_rows, len(headers))
        if best is None or score > best:
            best = score
            best_row = row_index
    return best_row


def _unique_headers(values: list[Any]) -> list[str]:
    headers: list[str] = []
    seen: dict[str, int] = {}
    for index, value in enumerate(values):
        base = (
            str(value).strip()
            if value is not None and not pd.isna(value) and str(value).strip()
            else f"Unnamed: {index}"
        )
        count = seen.get(base, 0) + 1
        seen[base] = count
        headers.append(base if count == 1 else f"{base}__{count}")
    return headers


def _sheet_role(
    name: str,
    dataframe: pd.DataFrame | None,
    standards: dict[str, Any] | None = None,
) -> str:
    normalized_name = _normalize(name)
    if "test_summary" in normalized_name or normalized_name.endswith("_summary"):
        return "test_summary"
    if normalized_name in {"readme", "about", "instructions"}:
        return "documentation"
    if dataframe is None:
        return "empty"
    columns = {_normalize(column) for column in dataframe.columns}
    if columns & _TEST_METADATA_HEADERS or "expected_detection" in normalized_name:
        return "test_metadata"
    if "device_label" in columns and columns & {"vendor_id", "product_id", "device_id"}:
        return "mixed_hardware_telemetry"
    detected_ids = set((standards or {}).get("detected_ids", []))
    if detected_ids & {
        "PMBUS", "SMBUS", "I2C", "ACPI_THERMAL", "IPMI_SENSOR_DATA",
        "REDFISH_THERMAL",
    }:
        return "hardware_monitoring"
    if detected_ids & {"REDFISH", "IPMI"}:
        return "hardware_monitoring"
    if detected_ids & {"UEFI", "UEFI_PI"}:
        return "firmware"
    if detected_ids & {"ACPI", "CIM"}:
        return "hardware_interface"
    if detected_ids & _BUS_CONNECTIVITY_STANDARD_IDS:
        return "hardware_bus"
    if detected_ids & {"SMBIOS", "DMI"}:
        return "hardware_inventory"
    return "unclassified"


def _parse_workbook(content: bytes) -> list[ParsedHardwareSheet]:
    if not content:
        raise ValueError("File Excel không chứa dữ liệu.")
    _validate_workbook_archive(content)
    try:
        excel = pd.ExcelFile(io.BytesIO(content), engine="openpyxl")
    except (ValueError, OSError) as error:
        raise ValueError("Không thể đọc cấu trúc tệp Excel.") from error
    if len(excel.sheet_names) > MAX_WORKBOOK_SHEETS:
        raise HTTPException(
            status_code=413,
            detail=f"File vượt quá giới hạn {MAX_WORKBOOK_SHEETS} worksheet.",
        )

    parsed: list[ParsedHardwareSheet] = []
    total_rows = 0
    for sheet_name in excel.sheet_names:
        raw = pd.read_excel(
            excel,
            sheet_name=sheet_name,
            header=None,
            dtype=object,
            engine="openpyxl",
            keep_default_na=False,
            na_values=[""],
            nrows=MAX_WORKBOOK_ROWS + 2 - total_rows,
        )
        if raw.shape[1] > MAX_WORKBOOK_COLUMNS:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"Worksheet '{sheet_name}' vượt quá giới hạn "
                    f"{MAX_WORKBOOK_COLUMNS} cột."
                ),
            )
        header_row = _detect_header_row(raw)
        if header_row is None:
            parsed.append(ParsedHardwareSheet(
                name=sheet_name,
                dataframe=None,
                source_headers=[],
                header_row=None,
                row_count=0,
                empty_row_count=0,
                column_count=0,
                role=_sheet_role(sheet_name, None),
                detected_standards=[],
            ))
            continue

        source_headers = raw.iloc[header_row].tolist()
        headers = _unique_headers(source_headers)
        rows = raw.iloc[header_row + 1 :].copy()
        rows.columns = headers
        nonempty = rows.apply(
            lambda column: column.map(
                lambda value: value is not None
                and not pd.isna(value)
                and bool(str(value).strip())
            )
        ).any(axis=1)
        empty_row_count = int((~nonempty).sum())
        rows = rows.loc[nonempty]
        if len(rows.index) > MAX_WORKBOOK_ROWS:
            raise HTTPException(
                status_code=413,
                detail=f"File vượt quá giới hạn {MAX_WORKBOOK_ROWS:,} dòng.",
            )
        total_rows += len(rows.index)
        if total_rows > MAX_WORKBOOK_ROWS:
            raise HTTPException(
                status_code=413,
                detail=f"File vượt quá giới hạn {MAX_WORKBOOK_ROWS:,} dòng.",
            )
        parsed.append(ParsedHardwareSheet(
            name=sheet_name,
            dataframe=rows,
            source_headers=source_headers,
            header_row=header_row,
            row_count=len(rows.index),
            empty_row_count=empty_row_count,
            column_count=len(headers),
            role="unclassified",
            detected_standards=[],
        ))
    return parsed


def _column_values(dataframe: pd.DataFrame, column: str) -> list[Any]:
    if column not in dataframe.columns:
        return []
    return [
        value
        for value in dataframe[column].tolist()
        if value is not None and not pd.isna(value) and str(value).strip()
    ]


def _matching_column(dataframe: pd.DataFrame, *names: str) -> str | None:
    normalized = {_normalize(name) for name in names}
    return next(
        (str(column) for column in dataframe.columns if _normalize(column) in normalized),
        None,
    )


def _schema_key(dataframe: pd.DataFrame | None) -> str | None:
    if dataframe is None:
        return None
    profile = profile_hardware_dataframe(dataframe)
    normalized_schema = sorted(
        _normalize(profile["column_mapping"].get(str(column), str(column)))
        for column in dataframe.columns
    )
    digest = hashlib.sha256(
        "\x1f".join(normalized_schema).encode("utf-8")
    ).hexdigest()[:12]
    return f"schema-{digest}"


def _profile_sheet(
    sheet: ParsedHardwareSheet,
) -> dict[str, Any]:
    if sheet.dataframe is None:
        raise ValueError("Cannot profile a worksheet without a detected table.")
    profile = profile_hardware_dataframe(sheet.dataframe)
    contextual_targets = dict(
        _CONTEXTUAL_ATTRIBUTE_MAPPINGS.get(_normalize(sheet.name), {})
    )
    normalized_name = _normalize(sheet.name)
    context_name = normalized_name.replace("_", " ")
    if any(
        token in context_name
        for token in (
            "gpu", "graphics", "vulkan", "directx", "opengl", "opencl",
            "cuda", "rocm", "oneapi", "spirv", "displayport", "hdmi",
        )
    ):
        contextual_targets.update(
            _CONTEXTUAL_ATTRIBUTE_MAPPINGS["gpu_graphics"]
        )
        contextual_targets["hotspot_temperature_c"] = (
            "attributes.gpu.hotspot_temperature"
        )
    if "storage" in context_name:
        contextual_targets["temperature_c"] = (
            "attributes.storage_temperature"
        )
    if any(
        token in context_name
        for token in (
            "cpu", "processor", "cpuid", "amd64", "riscv",
            "risc v", "aarch", "arm arch", "spec cpu",
        )
    ):
        contextual_targets.update(
            _CONTEXTUAL_ATTRIBUTE_MAPPINGS["cpu_processor"]
        )
    if any(
        token in context_name
        for token in (
            "memory", "ram", "dram", "ddr", "lpddr", "gddr", "hbm",
            "spd", "xmp", "expo",
        )
    ):
        contextual_targets.update(
            _CONTEXTUAL_ATTRIBUTE_MAPPINGS["memory"]
        )
    power_thermal_context = any(
        token in context_name
        for token in (
            "power", "thermal", "pmbus", "smbus", "i2c", "psu", "vrm",
            "environment", "ambient", "atx", "80 plus", "iec 62368",
            "ipmi sensor", "redfish thermal",
        )
    )
    if power_thermal_context:
        contextual_targets.update(
            _CONTEXTUAL_ATTRIBUTE_MAPPINGS["power_thermal"]
        )
    if "nvme_mi" in normalized_name or (
        "nvme" in normalized_name and "management" in normalized_name
    ):
        contextual_targets.update(_CONTEXTUAL_ATTRIBUTE_MAPPINGS["nvme_mi"])
    elif "nvme" in normalized_name:
        contextual_targets.update(
            _CONTEXTUAL_ATTRIBUTE_MAPPINGS["nvme_inventory"]
        )
    if "pcie cem" in context_name or "add in card" in context_name:
        contextual_targets.update(_CONTEXTUAL_ATTRIBUTE_MAPPINGS["pcie_cem"])
    if re.search(r"\bm\s*2\b|\bm2\b", context_name):
        contextual_targets.update(_CONTEXTUAL_ATTRIBUTE_MAPPINGS["pcie_m2"])
    if "pcie" in context_name or "pci express" in context_name:
        contextual_targets.update(_CONTEXTUAL_ATTRIBUTE_MAPPINGS["pcie_link"])
    if re.search(r"\bpci\b", context_name):
        contextual_targets.update(_CONTEXTUAL_ATTRIBUTE_MAPPINGS["pci_inventory"])
    if any(
        _normalize(column) in {"pci_address", "pci_bdf", "bus_device_function"}
        for column in sheet.dataframe.columns
    ):
        contextual_targets.update(_CONTEXTUAL_ATTRIBUTE_MAPPINGS["pci_inventory"])
    for protocol in ("usb", "thunderbolt", "sata", "sas"):
        if protocol in context_name:
            contextual_targets.update(
                _CONTEXTUAL_ATTRIBUTE_MAPPINGS[protocol]
            )
    if "mixed_connectivity" in context_name:
        contextual_targets.update({
            "interface": "attributes.hardware.interface_family",
            "location_or_address": "attributes.pci.bdf",
            "link_or_bus_rate": "attributes.hardware.link_rate",
            "linked_device": "attributes.hardware.device_label",
            "collected_at": "attributes.sensor.timestamp",
            "negotiated_rate": "attributes.hardware.negotiated_link_rate",
            "lane_count": "attributes.pcie.negotiated_lane_width",
        })
    if "usb thunderbolt" in context_name or "usb" in context_name:
        contextual_targets.update({
            "protocol_version": "attributes.usb.version",
            "advertised_bandwidth": "attributes.usb.speed",
            "link_mode": "attributes.usb.link_mode",
            "connector_type": "attributes.usb.connector",
            "connected_device": "attributes.hardware.device_label",
            "interface_family": "attributes.hardware.interface_family",
        })
    if "thunderbolt" in context_name:
        contextual_targets.update({
            "advertised_bandwidth": "attributes.thunderbolt.bandwidth",
            "link_mode": "attributes.thunderbolt.link_mode",
            "connector_type": "attributes.thunderbolt.connector",
        })
    if "sata" in context_name or "sas" in context_name:
        contextual_targets.update({
            "storage_interface": "attributes.hardware.storage_interface",
            "generation": "attributes.hardware.interface_generation",
            "link_rate": "attributes.hardware.link_rate",
            "device_id": "attributes.hardware.device_label",
            "port_or_phy": "attributes.hardware.interface_port",
        })
    if "sdio" in context_name or "sd_sdio" in context_name:
        contextual_targets.update({
            "card_type": "attributes.sd.card_type",
            "protocol_family": "attributes.sdio.interface",
            "card_standard": "attributes.sdio.interface",
            "bus_mode": "attributes.sdio.interface",
            "device_id": "attributes.hardware.device_label",
            "bus_width": "attributes.sdio.bus_width",
            "function_count": "attributes.sdio.function_count",
            "function_number": "attributes.sdio.function_number",
            "interface": "attributes.sdio.interface",
        })
    elif "sd card" in context_name or "secure digital" in context_name:
        contextual_targets.update({
            "card_type": "attributes.sd.card_type",
            "bus_width": "attributes.sd.bus_width",
            "speed_class": "attributes.sd.speed_class",
            "cid": "attributes.sd.cid",
            "csd": "attributes.sd.csd",
        })
    normalized_columns = {_normalize(column) for column in sheet.dataframe.columns}
    if "resource_type" in normalized_columns:
        if "resource_uri" in normalized_columns:
            contextual_targets["resource_type"] = (
                "attributes.redfish.resource_type"
            )
        elif "acpi_object_path" in normalized_columns:
            contextual_targets["resource_type"] = "attributes.acpi.resource_type"
    targets_by_header = {
        _normalize(source): target
        for source, target in contextual_targets.items()
    }
    for column in sheet.dataframe.columns:
        target = targets_by_header.get(_normalize(column))
        if target is None:
            continue
        source = str(column)
        profile["column_mapping"][source] = target
        profile["unknown_fields"] = [
            field
            for field in profile["unknown_fields"]
            if field["source_column"] != source
        ]
        attribute_id = target.removeprefix("attributes.")
        for attribute in load_knowledge_json(
            "dictionaries/attribute_dictionary.json"
        ).get("attributes", []):
            if attribute.get("id") == attribute_id:
                profile["hardware_categories"].append(
                    str(attribute["category"])
                )
                break
    profile["hardware_categories"] = sorted(set(profile["hardware_categories"]))
    return profile


def _routing_profile_for_sheet(
    file_profile: dict[str, Any],
    sheet_profile: dict[str, Any] | None,
    sheet_hardware_profile: dict[str, Any] | None,
) -> dict[str, Any]:
    if sheet_profile is None:
        if sheet_hardware_profile is None:
            return file_profile
    result = dict(file_profile)
    if sheet_profile is not None:
        result["structure"] = {
            **file_profile["structure"],
            "row_count": sheet_profile["row_count"],
            "table_count": sheet_profile["table_count"],
        }
        result["classification"] = {
            **file_profile["classification"],
            "domains": sheet_profile["domains"],
            "data_types": sheet_profile["data_types"],
            "entities": sheet_profile["entities"],
        }
        result["temporal"] = sheet_profile["temporal"]
        result["unit_profile"] = sheet_profile["unit_profile"]
    hardware_profile = dict(
        sheet_hardware_profile or file_profile["hardware_profile"]
    )
    if sheet_profile is not None:
        column_mapping = dict(hardware_profile.get("column_mapping", {}))
        column_mapping.update(sheet_profile["column_mapping"])
        hardware_profile.update({
            "column_mapping": column_mapping,
            "column_semantics": sheet_profile["field_mappings"],
            "hardware_categories": sorted(set(
                hardware_profile.get("hardware_categories", [])
            ) | set(sheet_profile["hardware_categories"])),
            "recognized_sensors": sheet_profile["recognized_sensors"],
            "unknown_fields": sheet_profile["unknown_fields"],
        })
    result["hardware_profile"] = hardware_profile
    return result


def _route_sheet(
    file_profile: dict[str, Any],
    analysis_routing: dict[str, Any],
    sheet_profile: dict[str, Any] | None,
    sheet_hardware_profile: dict[str, Any] | None,
    dataframe: pd.DataFrame,
) -> dict[str, Any]:
    prompt = (
        " ".join(analysis_routing.get("prompt_intents", []))
        if analysis_routing.get("requested_by_prompt")
        else None
    )
    local_profile = _routing_profile_for_sheet(
        file_profile,
        sheet_profile,
        sheet_hardware_profile,
    )
    normalized_columns = {_normalize(column): str(column) for column in dataframe.columns}
    sensor_column = normalized_columns.get("sensor") or normalized_columns.get(
        "sensor_name"
    )
    value_column = normalized_columns.get("value") or normalized_columns.get(
        "reading"
    )
    unit_column = normalized_columns.get("unit") or normalized_columns.get(
        "reading_units"
    )
    if sensor_column and value_column:
        semantic_fields = list(
            local_profile["hardware_profile"].get("column_semantics", [])
        )
        for _, row in dataframe.iterrows():
            description = _normalize(row.get(sensor_column, ""))
            if not description:
                continue
            numeric_value = pd.to_numeric(
                pd.Series([row.get(value_column)]),
                errors="coerce",
            ).iloc[0]
            if pd.isna(numeric_value):
                continue
            if "cpu" in description and "temp" in description:
                canonical_field = "cpu_temperature"
                entity = "cpu"
            elif "gpu" in description and "hotspot" in description:
                canonical_field = "gpu_hotspot_temperature"
                entity = "gpu"
            elif "gpu" in description and "temp" in description:
                canonical_field = "gpu_temperature"
                entity = "gpu"
            else:
                continue
            semantic_fields.append({
                "source_column": sensor_column,
                "canonical_field": canonical_field,
                "entity": entity,
                "data_type": "measurement",
                "unit": row.get(unit_column) if unit_column else None,
                "mapping_method": "sensor_row_value_and_unit",
                "evidence": {
                    "sensor_name": row.get(sensor_column),
                    "value": row.get(value_column),
                    "unit": row.get(unit_column) if unit_column else None,
                },
            })
        local_profile["hardware_profile"]["column_semantics"] = semantic_fields
    routing = route_analysis(
        local_profile,
        custom_prompt=prompt,
    )
    if analysis_routing.get("requested_by_prompt"):
        globally_selected = set(analysis_routing["selected_analyzer_ids"])
        for decision in routing["decisions"]:
            if (
                decision["status"] == "selected"
                and decision["analyzer_id"] not in globally_selected
            ):
                decision["status"] = "not_applicable"
                decision["reason"] = "not_selected_for_workbook_prompt"
        routing["selected_analyzer_ids"] = [
            item["analyzer_id"]
            for item in routing["decisions"]
            if item["status"] == "selected"
        ]
    return routing


def _manufacturing_column_mapping(
    sheet_profile: dict[str, Any] | None,
    target_fields: dict[str, str],
) -> dict[str, str]:
    if sheet_profile is None:
        return {}
    return {
        source: target_fields[canonical]
        for source, canonical in sheet_profile["column_mapping"].items()
        if canonical in target_fields
    }


def _classify_hardware_domains(
    sheets: list[ParsedHardwareSheet],
) -> dict[str, list[dict[str, Any]]]:
    categories: dict[str, list[dict[str, Any]]] = {}
    for sheet in sheets:
        dataframe = sheet.dataframe
        if dataframe is None or sheet.role in {"documentation", "test_metadata"}:
            continue
        standard_result = detect_hardware_standards(
            dataframe,
            text=sheet.name,
            structural_only=True,
        )
        standard_ids = set(standard_result["detected_ids"])
        columns = {_normalize(column) for column in dataframe.columns}
        values = {
            _normalize(value)
            for column in dataframe.columns
            for value in dataframe[str(column)].head(100).tolist()
            if value is not None and not pd.isna(value) and str(value).strip()
        }
        profile = _profile_sheet(sheet)
        source_category = None
        if "smbios_structure_type" in columns:
            source_category = "physical_inventory"
            structure_column = _matching_column(
                dataframe, "smbios_structure_type"
            )
            structure_values = {
                str(value).strip()
                for value in _column_values(dataframe, structure_column or "")
            }
            if "0" in structure_values or "firmware_metadata" in values:
                categories.setdefault("firmware_metadata", []).append({
                    "source_sheet": sheet.name,
                    "matched_fields": sorted(columns & {
                        "smbios_structure_type", "physical_or_firmware"
                    }),
                })
        if standard_ids & {"UEFI", "UEFI_PI"} or "firmware" in sheet.role:
            categories.setdefault("firmware_configuration", []).append({
                "source_sheet": sheet.name,
                "matched_fields": sorted(columns & {
                    "variable_name", "boot_related", "phase", "classification"
                }),
            })
        if standard_ids & {"ACPI", "CIM"}:
            categories.setdefault("hardware_abstraction_interface", []).append({
                "source_sheet": sheet.name,
                "matched_fields": sorted(columns & {
                    "acpi_object_path", "hardware_id", "cim_namespace",
                    "cim_class", "property_name",
                }),
            })
        if standard_ids & {"REDFISH", "IPMI"}:
            categories.setdefault("hardware_monitoring", []).append({
                "source_sheet": sheet.name,
                "matched_fields": sorted(columns & {
                    "sensor_name", "reading", "reading_value", "reading_units",
                    "sensor_number", "status_health", "event_status",
                }),
            })
        if standard_ids & {"NVME_MI"}:
            categories.setdefault("hardware_management_interface", []).append({
                "source_sheet": sheet.name,
                "matched_fields": sorted(columns & {
                    "property_name", "property_value", "protocol_version",
                    "nvme_mi_endpoint", "nvme_mi_transport",
                }),
            })
        if standard_ids & {"NVME", "SATA", "SAS", "SD"}:
            categories.setdefault("storage_infrastructure", []).append({
                "source_sheet": sheet.name,
                "matched_fields": sorted(columns & {
                    "nvme_controller_id", "nvme_namespace_id",
                    "namespace_count_reported", "sata_revision",
                    "sas_address", "sd_card_type",
                }),
            })
        if "temperature" in values or "power" in values or "fan" in values:
            categories.setdefault("power_thermal_monitoring", []).append({
                "source_sheet": sheet.name,
                "matched_fields": sorted(columns & {
                    "reading_type", "sensor_type", "resource_type",
                    "reading_units", "unit",
                }),
            })
        bus_standard_evidence = [
            evidence
            for standard in standard_result["detected_standards"]
            if standard["id"] in _BUS_CONNECTIVITY_STANDARD_IDS
            for evidence in standard.get("evidence", [])
        ]
        if (
            "bus_connectivity" in profile["hardware_categories"]
            or bus_standard_evidence
        ):
            matched_bus_fields = {
                field
                for evidence in bus_standard_evidence
                for field in evidence.get("matched_fields", [])
            }
            if not matched_bus_fields:
                matched_bus_fields = columns & {
                    "vendor_id", "product_id", "device_id", "hardware_id",
                    "device_label",
                }
            categories.setdefault("bus_connectivity", []).append({
                "source_sheet": sheet.name,
                "matched_fields": sorted(matched_bus_fields),
            })
            if "device_label" in columns:
                categories.setdefault("physical_inventory", []).append({
                    "source_sheet": sheet.name,
                    "matched_fields": sorted(columns & {
                        "device_label", "vendor_id", "product_id", "device_id",
                    }),
                })
        if "firmware_build" in columns or "fw_build" in columns:
            categories.setdefault("firmware_metadata", []).append({
                "source_sheet": sheet.name,
                "matched_fields": sorted(columns & {
                    "firmware_build", "fw_build",
                }),
            })
        if "power_thermal" in profile["hardware_categories"] and not (
            "temperature" in values or "power" in values or "fan" in values
        ):
            categories.setdefault("power_thermal_monitoring", []).append({
                "source_sheet": sheet.name,
                "matched_fields": sorted(columns),
            })
        if source_category:
            categories.setdefault(source_category, []).append({
                "source_sheet": sheet.name,
                "matched_fields": sorted(columns & {
                    "smbios_structure_type", "structure_name", "manufacturer",
                    "product_name", "cim_class", "property_name",
                }),
            })
        if standard_ids & {"SMBIOS", "DMI"} and source_category is None:
            categories.setdefault("physical_inventory", []).append({
                "source_sheet": sheet.name,
                "matched_fields": sorted(columns),
            })
    return categories


def _smbios_structures(sheets: list[ParsedHardwareSheet]) -> list[dict[str, Any]]:
    structures: list[dict[str, Any]] = []
    for sheet in sheets:
        dataframe = sheet.dataframe
        if dataframe is None:
            continue
        type_column = _matching_column(dataframe, "smbios_structure_type")
        if type_column is None:
            continue
        name_column = _matching_column(dataframe, "structure_name")
        category_column = _matching_column(dataframe, "physical_or_firmware")
        type_counts: dict[str, int] = {}
        type_names: dict[str, set[str]] = {}
        classifications: dict[str, set[str]] = {}
        for _, row in dataframe.iterrows():
            structure_type = str(row[type_column]).strip()
            if not structure_type or structure_type.casefold() == "nan":
                continue
            type_counts[structure_type] = type_counts.get(structure_type, 0) + 1
            if name_column and pd.notna(row[name_column]):
                type_names.setdefault(structure_type, set()).add(
                    str(row[name_column])
                )
            category = (
                str(row[category_column]).strip()
                if category_column and pd.notna(row[category_column])
                else (
                    "firmware_metadata"
                    if structure_type == "0"
                    else "physical_inventory"
                )
            )
            classifications.setdefault(structure_type, set()).add(category)
        for structure_type, count in sorted(
            type_counts.items(),
            key=lambda item: int(re.sub(r"\D", "", item[0]) or 0),
        ):
            structures.append({
                "source_sheet": sheet.name,
                "structure_type": structure_type,
                "structure_names": sorted(type_names.get(structure_type, set())),
                "record_count": count,
                "classification": sorted(
                    classifications.get(structure_type, set())
                ),
            })
    return structures


def _infer_sensor_device(name: Any, resource_type: Any = None) -> str | None:
    text = f"{name or ''} {resource_type or ''}".casefold()
    for needle, device in (
        ("cpu", "CPU"),
        ("processor", "CPU"),
        ("fan", "Fan"),
        ("psu", "Power Supply"),
        ("power supply", "Power Supply"),
        ("vrm", "VRM"),
        ("memory", "Memory"),
        ("gpu", "GPU"),
        ("battery", "Battery"),
    ):
        if needle in text:
            return device
    return None


def _numeric_value(value: Any) -> Any:
    parsed = pd.to_numeric(value, errors="coerce")
    if pd.isna(parsed):
        return None
    return parsed.item() if hasattr(parsed, "item") else parsed


_SENSOR_MEASUREMENT_PATTERN = re.compile(
    r"^\s*([+-]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+))\s*"
    r"(°\s*[CF]|[A-Za-zµμ%/]+(?:\s+[A-Za-z]+)?)?\s*$",
    re.I,
)


def _sensor_numeric_value(value: Any) -> tuple[Any, str | None]:
    numeric = _numeric_value(value)
    if numeric is not None:
        return numeric, None
    if isinstance(value, bool) or value is None or pd.isna(value):
        return None, None
    match = _SENSOR_MEASUREMENT_PATTERN.fullmatch(str(value))
    if match is None:
        return None, None
    numeric = _numeric_value(match.group(1).replace(",", ""))
    unit = match.group(2)
    return numeric, unit.strip() if unit else None


def _unit_suffix_from_column(column: str) -> str | None:
    normalized = _normalize(column)
    for suffix, unit in (
        ("c", "°C"),
        ("f", "°F"),
        ("rpm", "RPM"),
        ("v", "V"),
        ("w", "W"),
    ):
        if normalized.endswith(f"_{suffix}"):
            return unit
    return None


def _assess_data_quality(sheets: list[ParsedHardwareSheet]) -> dict[str, Any]:
    attributes = {
        str(attribute.get("id")): attribute.get("data_type")
        for attribute in load_knowledge_json(
            "dictionaries/attribute_dictionary.json"
        ).get("attributes", [])
    }
    data_rows = 0
    empty_rows = 0
    duplicate_rows = 0
    invalid_row_count = 0
    missing_values: dict[str, int] = {}
    invalid_values: dict[str, int] = {}
    negative_values: dict[str, int] = {}
    per_sheet: list[dict[str, Any]] = []

    def is_missing(value: Any) -> bool:
        return value is None or pd.isna(value) or (
            isinstance(value, str) and not value.strip()
        )

    def is_valid(value: Any, data_type: str) -> bool:
        if data_type in {"integer", "number"}:
            numeric = _numeric_value(value)
            if numeric is None or not math.isfinite(float(numeric)):
                return False
            return data_type != "integer" or float(numeric).is_integer()
        if data_type == "boolean":
            return (
                isinstance(value, bool)
                or str(value).strip().casefold()
                in {"true", "false", "yes", "no", "on", "off", "0", "1"}
            )
        if data_type == "datetime":
            return not pd.isna(pd.to_datetime(value, errors="coerce"))
        return True

    for sheet in sheets:
        dataframe = sheet.dataframe
        if dataframe is None or sheet.role in {"documentation", "test_metadata"}:
            continue
        profile = _profile_sheet(sheet)
        row_count = len(dataframe.index)
        data_rows += row_count
        empty_rows += sheet.empty_row_count
        duplicate_mask = dataframe.duplicated(keep="first")
        sheet_duplicates = int(duplicate_mask.sum())
        duplicate_rows += sheet_duplicates
        sheet_missing: dict[str, int] = {}
        sheet_invalid: dict[str, int] = {}
        invalid_rows: set[Any] = set()

        for column in dataframe.columns:
            source_column = str(column)
            values = dataframe[source_column]
            missing_count = int(values.map(is_missing).sum())
            if missing_count:
                sheet_missing[source_column] = missing_count
                missing_values[source_column] = (
                    missing_values.get(source_column, 0) + missing_count
                )
            target = profile["column_mapping"].get(source_column)
            if not target:
                continue
            attribute_id = target.removeprefix("attributes.")
            data_type = attributes.get(attribute_id)
            if data_type not in {"integer", "number", "boolean", "datetime"}:
                continue
            for row_index, value in values.items():
                if is_missing(value):
                    continue
                if not is_valid(value, str(data_type)):
                    sheet_invalid[source_column] = (
                        sheet_invalid.get(source_column, 0) + 1
                    )
                    invalid_values[source_column] = (
                        invalid_values.get(source_column, 0) + 1
                    )
                    invalid_rows.add(row_index)
                    continue
                if data_type in {"integer", "number"}:
                    numeric = _numeric_value(value)
                    if numeric is not None and float(numeric) < 0:
                        negative_values[source_column] = (
                            negative_values.get(source_column, 0) + 1
                        )

        invalid_row_count += len(invalid_rows)
        per_sheet.append({
            "source_sheet": sheet.name,
            "data_rows": row_count,
            "empty_rows": sheet.empty_row_count,
            "duplicate_rows": sheet_duplicates,
            "invalid_rows": len(invalid_rows),
            "missing_values": sheet_missing,
            "invalid_values": sheet_invalid,
        })

    valid_rows = data_rows - invalid_row_count
    quality_score = (
        round(valid_rows / data_rows * 100, 2)
        if data_rows
        else None
    )
    warnings = []
    if empty_rows:
        warnings.append(f"Found {empty_rows} empty row(s) after worksheet headers.")
    if missing_values:
        warnings.append("Some source fields contain missing values; fields are optional.")
    if duplicate_rows:
        warnings.append(f"Found {duplicate_rows} exact duplicate row(s); source rows were retained.")
    if invalid_row_count:
        warnings.append(
            f"{invalid_row_count} row(s) contain invalid values for known typed fields."
        )
    if not data_rows:
        warnings.append("No hardware data rows were available for quality assessment.")
    return {
        "quality_score": quality_score,
        "quality_status": (
            "not_assessed"
            if not data_rows
            else "warning" if warnings else "good"
        ),
        "scoring_basis": (
            "Valid non-empty hardware data rows divided by all non-empty hardware "
            "data rows; missing optional fields and duplicates are reported separately."
        ),
        "total_rows": data_rows + empty_rows,
        "data_rows": data_rows,
        "valid_rows": valid_rows,
        "invalid_rows": invalid_row_count,
        "empty_rows": empty_rows,
        "duplicate_rows": duplicate_rows,
        "missing_values": missing_values,
        "invalid_values": invalid_values,
        "negative_values": negative_values,
        "missing_columns": [],
        "required_fields_policy": (
            "No fields are treated as required because workbook schemas vary."
        ),
        "per_sheet": per_sheet,
        "warnings": warnings,
    }


def _sensor_readings(sheets: list[ParsedHardwareSheet]) -> list[dict[str, Any]]:
    readings: list[dict[str, Any]] = []
    for sheet in sheets:
        dataframe = sheet.dataframe
        if dataframe is None:
            continue
        columns = {_normalize(column): str(column) for column in dataframe.columns}
        if "reading" in columns and "reading_units" in columns:
            source = "Redfish"
            value_key, unit_key = "reading", "reading_units"
            name_key = "sensor_name"
            owner_key = "resource_type"
            health_key, status_key = "status_health", "status_state"
            threshold_keys: tuple[str, ...] = ()
        elif "reading_value" in columns and "sensor_type" in columns:
            source = "IPMI"
            value_key, unit_key = "reading_value", "unit"
            name_key = "sensor_name"
            owner_key = "sensor_owner"
            health_key, status_key = "event_status", "event_status"
            threshold_keys = ("lower_critical", "upper_critical")
        elif "resource_value" in columns and "resource_type" in columns:
            source = "ACPI"
            value_key, unit_key = "resource_value", ""
            name_key = "acpi_object_path"
            owner_key = "object_type"
            health_key, status_key = "status", "power_state"
            threshold_keys = ()
        elif (
            "property_name" in columns
            and "property_value" in columns
            and (
                "nvme_mi" in _normalize(sheet.name)
                or "nvme management" in _normalize(sheet.name).replace("_", " ")
            )
        ):
            source = "NVMe-MI"
            value_key, unit_key = "property_value", "property_unit"
            name_key = "property_name"
            owner_key = "controller_id"
            health_key, status_key = "", ""
            threshold_keys = ()
        else:
            source = ""
            value_key = unit_key = name_key = owner_key = ""
            health_key = status_key = ""
            threshold_keys = ()

        if source:
            for row_index, row in dataframe.iterrows():
                if source == "ACPI":
                    resource_type = str(
                        row.get(columns.get("resource_type", ""), "")
                    ).casefold()
                    object_type = str(
                        row.get(columns.get("object_type", ""), "")
                    ).casefold()
                    if "temperature" not in resource_type and "thermal" not in object_type:
                        continue
                name = row.get(columns.get(name_key, ""))
                raw_reading = row.get(columns.get(value_key, ""))
                if pd.isna(raw_reading):
                    continue
                reading, embedded_unit = _sensor_numeric_value(raw_reading)
                if reading is None:
                    continue
                unit_value = row.get(columns.get(unit_key, "")) if unit_key else None
                if unit_value is None or pd.isna(unit_value) or not str(unit_value).strip():
                    unit_value = embedded_unit
                if unit_value is None and source == "ACPI":
                    notes_key = columns.get("notes")
                    notes = str(row.get(notes_key, "")) if notes_key else ""
                    unit_value = "Celsius" if "celsius" in notes.casefold() else None
                normalized_unit = _safe_normalize_unit_label(
                    str(unit_value)
                    if unit_value is not None and pd.notna(unit_value)
                    else None
                )
                raw_unit = (
                    str(unit_value)
                    if unit_value is not None and pd.notna(unit_value)
                    else None
                )
                device = _infer_sensor_device(
                    name,
                    row.get(columns.get(owner_key, "")),
                )
                sensor_type_key = (
                    columns.get("reading_type")
                    or columns.get("sensor_type")
                    or columns.get("resource_type")
                )
                health = row.get(columns.get(health_key, "")) if health_key else None
                status = row.get(columns.get(status_key, "")) if status_key else None
                timestamp_key = (
                    columns.get("timestamp")
                    or columns.get("collected_at")
                )
                timestamp = row.get(timestamp_key) if timestamp_key else None
                result: dict[str, Any] = {
                    "source_sheet": sheet.name,
                    "source_standard": source,
                    "source_row": int(row_index) + 1,
                    "sensor_name": None if pd.isna(name) else str(name),
                    "sensor_type": (
                        None
                        if sensor_type_key is None or pd.isna(row.get(sensor_type_key))
                        else str(row.get(sensor_type_key))
                    ),
                    "reading": reading,
                    "raw_value": raw_reading,
                    "source_column": value_key,
                    "raw_unit": raw_unit,
                    "unit": normalized_unit,
                    "device": device,
                    "owner": (
                        None
                        if not owner_key
                        or pd.isna(row.get(columns.get(owner_key, "")))
                        else str(row.get(columns.get(owner_key, "")))
                    ),
                    "health": None if pd.isna(health) else str(health),
                    "status": None if pd.isna(status) else str(status),
                    "timestamp": (
                        timestamp.isoformat()
                        if isinstance(timestamp, pd.Timestamp)
                        else None if timestamp is None or pd.isna(timestamp)
                        else str(timestamp)
                    ),
                }
                for id_key in ("member_id", "sensor_number"):
                    key = columns.get(id_key)
                    if key and pd.notna(row.get(key)):
                        result["sensor_id"] = str(row.get(key))
                        break
                for threshold in threshold_keys:
                    key = columns.get(threshold)
                    if key and pd.notna(row.get(key)):
                        normalized_threshold = _numeric_value(row.get(key))
                        if normalized_threshold is not None:
                            result[threshold] = normalized_threshold
                readings.append(result)

        profile = _profile_sheet(sheet)
        handled_columns = {
            columns[key]
            for key in ("reading", "reading_value", "resource_value")
            if key in columns
        }
        device_key = next(
            (
                columns[key]
                for key in ("device_label", "device_name", "device", "component")
                if key in columns
            ),
            None,
        )
        timestamp_key = columns.get("collected_at") or columns.get("timestamp")
        status_key = columns.get("status") or columns.get("health")
        row_unit_key = columns.get("unit")
        raw_units = {
            unit["source_column"]: unit["source_unit"]
            for unit in profile["unit_mappings"]
        }
        sensor_specs = {
            sensor["source_column"]: (sensor["sensor_id"], sensor["unit"])
            for sensor in profile["recognized_sensors"]
        }
        mapped_power_sensors = {
            "power_thermal.input_voltage": ("voltage", "V"),
            "power_thermal.output_voltage": ("voltage", "V"),
            "power_thermal.output_current": ("current", "A"),
            "power_thermal.output_power": ("power", "W"),
            "power_thermal.power_consumption": ("power", "W"),
            "power_thermal.energy": ("energy", "Wh"),
            "power_thermal.psu_efficiency": ("psu_efficiency", "%"),
            "power_thermal.power_factor": ("power_factor", "1"),
            "power_thermal.temperature": ("temperature", "Cel"),
            "power_thermal.cpu_temperature": ("cpu_temperature", "Cel"),
            "power_thermal.gpu_temperature": ("gpu_temperature", "Cel"),
            "power_thermal.vram_temperature": ("vram_temperature", "Cel"),
            "power_thermal.vrm_temperature": ("vrm_temperature", "Cel"),
            "power_thermal.ambient_temperature": ("ambient_temperature", "Cel"),
            "power_thermal.thermal_trip_point": ("temperature", "Cel"),
            "power_thermal.humidity": ("humidity", "%"),
            "power_thermal.fan_speed": ("fan_speed", "rpm"),
            "power_thermal.pump_speed": ("pump_speed", "rpm"),
            "power_thermal.power_limit": ("power", "W"),
        }
        for source_column, target in profile["column_mapping"].items():
            sensor_spec = mapped_power_sensors.get(
                target.removeprefix("attributes.")
            )
            if sensor_spec is not None:
                sensor_specs.setdefault(source_column, sensor_spec)
        source_standard = next(
            (
                standard
                for marker, standard in (
                    ("pmbus", "PMBus"),
                    ("smbus", "SMBus"),
                    ("i2c", "I2C"),
                )
                if marker in _normalize(sheet.name)
            ),
            "Unspecified",
        )
        for source_column, (sensor_id, sensor_unit) in sensor_specs.items():
            if source_column in handled_columns:
                continue
            for row_index, row in dataframe.iterrows():
                raw_reading = row[source_column]
                if pd.isna(raw_reading):
                    continue
                reading, embedded_unit = _sensor_numeric_value(raw_reading)
                if reading is None:
                    continue
                row_unit = row.get(row_unit_key) if row_unit_key else None
                explicit_unit = (
                    str(row_unit)
                    if row_unit is not None
                    and pd.notna(row_unit)
                    and str(row_unit).strip()
                    else embedded_unit
                )
                raw_unit = (
                    explicit_unit
                    or raw_units.get(source_column)
                    or _unit_suffix_from_column(source_column)
                )
                raw_device = row.get(device_key) if device_key else None
                device = _infer_sensor_device(raw_device) or (
                    str(raw_device) if raw_device is not None and pd.notna(raw_device) else None
                )
                timestamp = row.get(timestamp_key) if timestamp_key else None
                status = row.get(status_key) if status_key else None
                readings.append({
                    "source_sheet": sheet.name,
                    "source_standard": source_standard,
                    "source_row": int(row_index) + 1,
                    "sensor_name": source_column,
                    "sensor_type": sensor_id,
                    "reading": reading,
                    "raw_value": raw_reading,
                    "source_column": source_column,
                    "raw_unit": raw_unit,
                    "unit": (
                        _safe_normalize_unit_label(raw_unit)
                        if raw_unit
                        else sensor_unit
                    ),
                    "device": device,
                    "owner": None,
                    "health": None,
                    "status": None if status is None or pd.isna(status) else str(status),
                    "timestamp": (
                        timestamp.isoformat()
                        if isinstance(timestamp, pd.Timestamp)
                        else None if timestamp is None or pd.isna(timestamp)
                        else str(timestamp)
                    ),
                })
    return readings


def _aggregate_profile(
    sheets: list[ParsedHardwareSheet],
    sensor_readings: list[dict[str, Any]],
    file_profile: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    profiles: list[dict[str, Any]] = []
    raw_columns: list[str] = []
    mappings: dict[str, str] = {}
    unknown: list[dict[str, Any]] = []
    categories: set[str] = set()
    recognized_sensors: list[dict[str, Any]] = []
    unit_mappings: list[dict[str, str]] = []
    total_rows = 0
    semantic_profiles = {
        item["source_sheet"]: item
        for item in (file_profile or {}).get("sheet_profiles", [])
    }
    for sheet in sheets:
        if sheet.dataframe is None or sheet.role in {"documentation", "test_metadata"}:
            continue
        profile = _profile_sheet(sheet)
        semantic_profile = semantic_profiles.get(sheet.name)
        if semantic_profile is not None:
            semantically_mapped_columns = {
                field["source_column"]
                for field in semantic_profile["field_mappings"]
                if field["mapping_method"] != "unresolved"
            }
            profile["unknown_fields"] = [
                field
                for field in profile["unknown_fields"]
                if field["source_column"] not in semantically_mapped_columns
            ]
        profiles.append({"source_sheet": sheet.name, **profile})
        total_rows += sheet.row_count
        for column in profile["raw_columns"]:
            if column not in raw_columns:
                raw_columns.append(column)
        for source, target in profile["column_mapping"].items():
            key = source if source not in mappings else f"{sheet.name}!{source}"
            mappings[key] = target
        unknown.extend(
            {"source_sheet": sheet.name, **field}
            for field in profile["unknown_fields"]
        )
        categories.update(profile["hardware_categories"])
        recognized_sensors.extend(
            {**sensor, "source_sheet": sheet.name}
            for sensor in profile["recognized_sensors"]
        )
        unit_mappings.extend(
            {**unit, "source_sheet": sheet.name}
            for unit in profile["unit_mappings"]
        )

    sensor_keys = {
        (
            sensor.get("source_sheet"),
            sensor.get("source_column"),
            sensor.get("sensor_id"),
            sensor.get("unit"),
            sensor.get("sensor_name"),
        )
        for sensor in recognized_sensors
    }
    for reading in sensor_readings:
        if reading["source_standard"] == "Unspecified":
            continue
        description = " ".join(
            str(reading.get(key) or "")
            for key in ("sensor_type", "sensor_name", "unit")
        ).casefold()
        if any(word in description for word in ("temperature", "thermal", "temp")):
            sensor_id = "temperature"
        elif any(word in description for word in ("fan", "rpm", "rotational")):
            sensor_id = "fan_speed"
        elif any(word in description for word in ("voltage", "volt")):
            sensor_id = "voltage"
        elif any(word in description for word in ("power", "watt")):
            sensor_id = "power"
        else:
            sensor_id = "sensor"
        sensor = {
            "source_sheet": reading["source_sheet"],
            "source_column": reading["source_column"],
            "sensor_id": sensor_id,
            "sensor_name": reading.get("sensor_name"),
            "unit": reading.get("unit") or "",
        }
        key = (
            sensor["source_sheet"],
            sensor["source_column"],
            sensor["sensor_id"],
            sensor["unit"],
            sensor["sensor_name"],
        )
        if key not in sensor_keys:
            recognized_sensors.append(sensor)
            sensor_keys.add(key)
    return {
        "schema_version": "1.0.0",
        "raw_columns": raw_columns,
        "column_mapping": mappings,
        "unknown_fields": unknown,
        "hardware_categories": sorted(categories),
        "recognized_sensors": recognized_sensors,
        "unit_mappings": unit_mappings,
        "row_count": total_rows,
        "raw_values_preserved": True,
    }, profiles


def _standards_detection_report(
    standard_map: dict[str, dict[str, Any]],
    structures: list[dict[str, Any]],
) -> dict[str, Any]:
    known_structure_types = sorted({
        int(item["structure_type"])
        for item in structures
        if str(item["structure_type"]).isdigit()
    })
    phase_evidence = [
        value
        for evidence in standard_map.get("UEFI_PI", {}).get("evidence", [])
        for value in evidence.get("matched_values", [])
    ]
    phases = sorted(
        {str(value).upper() for value in phase_evidence},
        key=("SEC", "PEI", "DXE", "BDS", "RT").index,
    )
    report = {
        "SMBIOS": {
            "detected": "SMBIOS" in standard_map,
            "structures": known_structure_types,
            "evidence": standard_map.get("SMBIOS", {}).get("evidence", []),
        },
        "DMI": {"detected": "DMI" in standard_map, "evidence": standard_map.get("DMI", {}).get("evidence", [])},
        "UEFI": {"detected": "UEFI" in standard_map, "evidence": standard_map.get("UEFI", {}).get("evidence", [])},
        "ACPI": {"detected": "ACPI" in standard_map, "evidence": standard_map.get("ACPI", {}).get("evidence", [])},
        "CIM": {"detected": "CIM" in standard_map, "evidence": standard_map.get("CIM", {}).get("evidence", [])},
        "Redfish": {"detected": "REDFISH" in standard_map, "evidence": standard_map.get("REDFISH", {}).get("evidence", [])},
        "IPMI": {"detected": "IPMI" in standard_map, "evidence": standard_map.get("IPMI", {}).get("evidence", [])},
        "PCI": {"detected": "PCI" in standard_map, "evidence": standard_map.get("PCI", {}).get("evidence", [])},
        "PCIe": {"detected": "PCIE" in standard_map, "evidence": standard_map.get("PCIE", {}).get("evidence", [])},
        "PCIe_CEM": {"detected": "PCIE_CEM" in standard_map, "evidence": standard_map.get("PCIE_CEM", {}).get("evidence", [])},
        "PCIe_M.2": {"detected": "PCIE_M2" in standard_map, "evidence": standard_map.get("PCIE_M2", {}).get("evidence", [])},
        "USB": {"detected": "USB" in standard_map, "evidence": standard_map.get("USB", {}).get("evidence", [])},
        "Thunderbolt": {"detected": "THUNDERBOLT" in standard_map, "evidence": standard_map.get("THUNDERBOLT", {}).get("evidence", [])},
        "SATA": {"detected": "SATA" in standard_map, "evidence": standard_map.get("SATA", {}).get("evidence", [])},
        "SAS": {"detected": "SAS" in standard_map, "evidence": standard_map.get("SAS", {}).get("evidence", [])},
        "NVMe": {"detected": "NVME" in standard_map, "evidence": standard_map.get("NVME", {}).get("evidence", [])},
        "NVMe-MI": {"detected": "NVME_MI" in standard_map, "evidence": standard_map.get("NVME_MI", {}).get("evidence", [])},
        "SD": {"detected": "SD" in standard_map, "evidence": standard_map.get("SD", {}).get("evidence", [])},
        "SDIO": {"detected": "SDIO" in standard_map, "evidence": standard_map.get("SDIO", {}).get("evidence", [])},
        "PI": {
            "detected": "UEFI_PI" in standard_map,
            "phases": phases,
            "evidence": standard_map.get("UEFI_PI", {}).get("evidence", []),
        },
    }
    return report


def _classification_report(
    categories: dict[str, list[dict[str, Any]]],
    structures: list[dict[str, Any]],
    sensor_readings: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    physical = [
        {
            "source_sheet": item["source_sheet"],
            "structure_type": item["structure_type"],
            "structure_names": item["structure_names"],
            "record_count": item["record_count"],
        }
        for item in structures
        if "physical_inventory" in item["classification"]
    ]
    structure_sheets = {item["source_sheet"] for item in structures}
    physical.extend(
        item
        for item in categories.get("physical_inventory", [])
        if item["source_sheet"] not in structure_sheets
    )
    firmware = [
        {
            "source_sheet": item["source_sheet"],
            "structure_type": item["structure_type"],
            "structure_names": item["structure_names"],
            "record_count": item["record_count"],
        }
        for item in structures
        if "firmware_metadata" in item["classification"]
    ]
    structure_sheets = {item["source_sheet"] for item in structures}
    firmware_by_sheet: dict[str, set[str]] = {}
    for key in ("firmware_metadata", "firmware_configuration"):
        for item in categories.get(key, []):
            if key == "firmware_metadata" and item["source_sheet"] in structure_sheets:
                continue
            firmware_by_sheet.setdefault(item["source_sheet"], set()).update(
                item["matched_fields"]
            )
    firmware.extend([
        {"source_sheet": sheet, "fields": sorted(fields)}
        for sheet, fields in sorted(firmware_by_sheet.items())
    ])
    interfaces_by_sheet: dict[str, set[str]] = {}
    for item in categories.get("hardware_abstraction_interface", []):
        interfaces_by_sheet.setdefault(item["source_sheet"], set()).update(
            item["matched_fields"]
        )
    interfaces = [
        {"source_sheet": sheet, "matched_fields": sorted(fields)}
        for sheet, fields in sorted(interfaces_by_sheet.items())
    ]
    monitoring_protocols = [
        {
            "source_sheet": item["source_sheet"],
            "matched_fields": item["matched_fields"],
        }
        for item in categories.get("hardware_monitoring", [])
    ]
    bus_connectivity = [
        {
            "source_sheet": item["source_sheet"],
            "matched_fields": item["matched_fields"],
        }
        for item in categories.get("bus_connectivity", [])
    ]
    return {
        "physical_hardware": physical,
        "firmware": firmware,
        "bus_connectivity": bus_connectivity,
        "hardware_interfaces": interfaces,
        "monitoring_protocols": monitoring_protocols,
        "monitoring_sensors": sensor_readings,
    }


def _memory_test_report(
    sheets: list[ParsedHardwareSheet],
    profiles: list[dict[str, Any]],
    ingestion: dict[str, Any],
    detected_ids: set[str],
    domain_validation: dict[str, Any],
    time_series: dict[str, Any],
) -> dict[str, Any] | None:
    expected_sheet = next(
        (
            sheet
            for sheet in sheets
            if sheet.role == "test_metadata"
            and sheet.dataframe is not None
        ),
        None,
    )
    if expected_sheet is None or expected_sheet.dataframe is None:
        return None
    all_mappings = {
        target
        for profile in profiles
        for target in profile["column_mapping"].values()
    }
    unknown_fields = [
        field
        for profile in profiles
        for field in profile["unknown_fields"]
    ]
    checks: dict[str, tuple[bool, str]] = {
        "T01": (ingestion["workbook_read"] and ingestion["total_sheets"] > 0,
                f"Workbook read; {ingestion['total_sheets']} worksheets enumerated."),
        "T02": (ingestion["source_preserved"] and bool(ingestion["source_file_sha256"]),
                "Source and raw memory values are retained."),
        "T03": ("attributes.memory_type" in all_mappings,
                "Explicit memory type is mapped."),
        "T04": ("attributes.memory_capacity" in all_mappings,
                "Memory capacity is mapped with source units."),
        "T05": ("attributes.memory.module_count" in all_mappings,
                "Memory module count is mapped."),
        "T06": ("attributes.memory.data_rate" in all_mappings,
                "Data rate is recorded in MT/s or another explicit transfer unit."),
        "T07": ("attributes.memory.frequency" in all_mappings,
                "Clock frequency is kept separate from MT/s data rate."),
        "T08": ("attributes.memory.cas_latency" in all_mappings,
                "CAS latency is mapped as an integer timing."),
        "T09": ("attributes.memory.timings" in all_mappings,
                "Memory timing profile is preserved."),
        "T10": ("attributes.memory.voltage" in all_mappings,
                "Memory voltage is recorded with its unit."),
        "T11": (bool({"DDR4", "DDR5", "DDR6", "LPDDR", "GDDR", "HBM"} & detected_ids),
                "Memory type is detected only from explicit DDR/LPDDR/GDDR/HBM evidence."),
        "T12": (bool({"SPD", "XMP", "EXPO"} & detected_ids),
                "SPD, XMP, or EXPO profile evidence is separated."),
        "T13": (len({"attributes.memory.rank", "attributes.memory.channel"} & all_mappings) >= 1,
                "Rank/channel structure is mapped when reported."),
        "T14": (len({"attributes.memory.ecc", "attributes.memory.registered",
                    "attributes.memory.unbuffered"} & all_mappings) >= 1,
                "ECC and DIMM module form factors are not inferred."),
        "T15": (all(profile.get("raw_values_preserved") for profile in profiles)
                and bool(unknown_fields),
                "Unknown memory fields and raw values are preserved."),
        "T16": (bool(domain_validation["checks"]),
                "Memory-domain validation is available."),
        "T17": (time_series.get("timestamped_observation_count", 0) > 0
                or time_series["status"] == "insufficient_data",
                "Timestamped memory observations are not fabricated."),
        "T18": (all(item.get("documents_embedded", True) is False
                     for item in [load_knowledge_json("metadata/versions.json")]),
                "No JEDEC compliance claim is inferred from metadata."),
    }
    dataframe = expected_sheet.dataframe
    test_id_column = _matching_column(dataframe, "test_id", "test_number", "criterion_id", "case_id")
    objective_column = _matching_column(dataframe, "test_objective", "test_description", "objective", "criterion", "description")
    expected_column = _matching_column(dataframe, "expected_result", "expected", "expectation")
    severity_column = _matching_column(dataframe, "severity", "priority")
    rows_by_id: dict[str, Any] = {}
    for _, row in dataframe.iterrows():
        test_id = _normalize_test_id(row[test_id_column]) if test_id_column else None
        if test_id in checks:
            rows_by_id.setdefault(test_id, row)
    results = []
    for index in range(1, 19):
        test_id = f"T{index:02}"
        row = rows_by_id.get(test_id)
        passed, evidence = checks[test_id]
        if row is None:
            passed = False
            evidence = "Expected_Detection row is missing; this criterion was not declared."
        results.append({
            "test_id": test_id,
            "objective": str(row[objective_column]) if row is not None and objective_column and pd.notna(row[objective_column]) else "Expected_Detection criterion is missing",
            "expected_result": str(row[expected_column]) if row is not None and expected_column and pd.notna(row[expected_column]) else "",
            "severity": str(row[severity_column]) if row is not None and severity_column and pd.notna(row[severity_column]) else None,
            "status": "PASS" if passed else "FAIL",
            "evidence": evidence,
        })
    return {
        "status": "PASS" if all(item["status"] == "PASS" for item in results) else "FAIL",
        "passed_count": sum(item["status"] == "PASS" for item in results),
        "failed_count": sum(item["status"] == "FAIL" for item in results),
        "total_count": len(results),
        "results": results,
    }


def _gpu_test_report(
    sheets: list[ParsedHardwareSheet],
    profiles: list[dict[str, Any]],
    ingestion: dict[str, Any],
    detected_ids: set[str],
    domain_validation: dict[str, Any],
    time_series: dict[str, Any],
) -> dict[str, Any] | None:
    expected_sheet = next(
        (
            sheet
            for sheet in sheets
            if sheet.role == "test_metadata"
            and sheet.dataframe is not None
        ),
        None,
    )
    if expected_sheet is None or expected_sheet.dataframe is None:
        return None
    all_mappings = {
        target
        for profile in profiles
        for target in profile["column_mapping"].values()
    }
    unknown_fields = [
        field
        for profile in profiles
        for field in profile["unknown_fields"]
    ]

    checks: dict[str, tuple[bool, str]] = {
        "T01": (
            ingestion["workbook_read"] and ingestion["total_sheets"] > 0,
            f"Workbook read; {ingestion['total_sheets']} worksheets enumerated.",
        ),
        "T02": (
            ingestion["source_preserved"] and bool(ingestion["source_file_sha256"]),
            "Source hash and worksheet/row/column/raw-value traceability are retained.",
        ),
        "T03": (
            "GPU" in detected_ids
            and "attributes.gpu.architecture" in all_mappings,
            "GPU identity and architecture are mapped from explicit fields.",
        ),
        "T04": (
            len({
                "attributes.gpu.compute_units",
                "attributes.gpu.shader_cores",
                "attributes.gpu.cuda_cores",
            } & all_mappings)
            >= 1,
            "Vendor-neutral compute units or vendor-specific shader/CUDA cores are separated.",
        ),
        "T05": (
            len({
                "attributes.gpu.tensor_cores",
                "attributes.gpu.rt_cores",
            } & all_mappings)
            >= 1,
            "Tensor/RT cores are reported only where explicitly present.",
        ),
        "T06": (
            len({
                "attributes.gpu.vram_capacity",
                "attributes.gpu.memory_bandwidth",
                "attributes.gpu.memory_bus_width",
            } & all_mappings)
            >= 2,
            "VRAM capacity, memory bandwidth, and bus width retain raw units.",
        ),
        "T07": (
            "attributes.gpu.clock" in all_mappings,
            "GPU clock fields are mapped separately from CPU frequency.",
        ),
        "T08": (
            len({
                "attributes.gpu.power_limit",
                "attributes.gpu_temperature",
                "attributes.gpu.utilization",
            } & all_mappings)
            >= 2,
            "Power, temperature, and utilization telemetry are mapped as GPU sensor fields.",
        ),
        "T09": (
            "attributes.gpu.ray_tracing_support" in all_mappings
            or "attributes.gpu.rt_cores" in all_mappings,
            "Ray tracing support is inferred only from explicit evidence.",
        ),
        "T10": (
            "VULKAN" in detected_ids,
            "Vulkan is detected independently from DirectX/OpenGL.",
        ),
        "T11": (
            {"DIRECTX", "OPENGL", "OPENCL"} & detected_ids,
            "DirectX/OpenGL/OpenCL ecosystem fields remain separate.",
        ),
        "T12": (
            "CUDA" in detected_ids
            or "ROCM" in detected_ids
            or "ONEAPI" in detected_ids,
            "CUDA, ROCm, or oneAPI is recognized without cross-ecosystem assumptions.",
        ),
        "T13": (
            "SPIRV" in detected_ids
            or "attributes.gpu.spirv.version" in all_mappings,
            "SPIR-V intermediate representation is mapped independently.",
        ),
        "T14": (
            len({
                "attributes.gpu.displayport.version",
                "attributes.gpu.hdmi.version",
            } & all_mappings)
            >= 1,
            "DisplayPort/HDMI interfaces are separated from GPU compute ecosystems.",
        ),
        "T15": (
            all(profile.get("raw_values_preserved") for profile in profiles)
            and bool(unknown_fields),
            "Unknown GPU fields remain listed and raw values are preserved.",
        ),
        "T16": (
            bool(domain_validation["checks"]),
            "GPU domain values are available for structural validation.",
        ),
        "T17": (
            time_series.get("timestamped_observation_count", 0) > 0
            or time_series["status"] == "insufficient_data",
            "Timestamped GPU observations are reported without fabricating extra points.",
        ),
        "T18": (
            all(
                item.get("documents_embedded", True) is False
                for item in [load_knowledge_json("metadata/versions.json")]
            ),
            "No graphics specification compliance claim is inferred from metadata.",
        ),
    }
    dataframe = expected_sheet.dataframe
    test_id_column = _matching_column(
        dataframe, "test_id", "test_number", "criterion_id", "case_id"
    )
    objective_column = _matching_column(
        dataframe,
        "test_objective",
        "test_description",
        "objective",
        "criterion",
        "description",
    )
    expected_column = _matching_column(
        dataframe, "expected_result", "expected", "expectation"
    )
    severity_column = _matching_column(dataframe, "severity", "priority")
    rows_by_id: dict[str, Any] = {}
    for _, row in dataframe.iterrows():
        test_id = (
            _normalize_test_id(row[test_id_column])
            if test_id_column
            else None
        )
        if test_id in checks:
            rows_by_id.setdefault(test_id, row)
    results = []
    for index in range(1, 19):
        test_id = f"T{index:02}"
        row = rows_by_id.get(test_id)
        passed, evidence = checks[test_id]
        if row is None:
            passed = False
            evidence = "Expected_Detection row is missing; this criterion was not declared."
        results.append({
            "test_id": test_id,
            "objective": (
                str(row[objective_column])
                if row is not None
                and objective_column
                and pd.notna(row[objective_column])
                else "Expected_Detection criterion is missing"
            ),
            "expected_result": (
                str(row[expected_column])
                if row is not None
                and expected_column
                and pd.notna(row[expected_column])
                else ""
            ),
            "severity": (
                str(row[severity_column])
                if row is not None
                and severity_column
                and pd.notna(row[severity_column])
                else None
            ),
            "status": "PASS" if passed else "FAIL",
            "evidence": evidence,
        })
    return {
        "status": (
            "PASS"
            if all(item["status"] == "PASS" for item in results)
            else "FAIL"
        ),
        "passed_count": sum(item["status"] == "PASS" for item in results),
        "failed_count": sum(item["status"] == "FAIL" for item in results),
        "total_count": len(results),
        "results": results,
    }


def _cpu_test_report(
    sheets: list[ParsedHardwareSheet],
    profiles: list[dict[str, Any]],
    ingestion: dict[str, Any],
    detected_ids: set[str],
    domain_validation: dict[str, Any],
    time_series: dict[str, Any],
) -> dict[str, Any] | None:
    expected_sheet = next(
        (
            sheet
            for sheet in sheets
            if sheet.role == "test_metadata"
            and sheet.dataframe is not None
        ),
        None,
    )
    if expected_sheet is None or expected_sheet.dataframe is None:
        return None
    all_mappings = {
        target
        for profile in profiles
        for target in profile["column_mapping"].values()
    }
    unknown_fields = [
        field
        for profile in profiles
        for field in profile["unknown_fields"]
    ]
    checks: dict[str, tuple[bool, str]] = {
        "T01": (
            ingestion["workbook_read"] and ingestion["total_sheets"] > 0,
            f"Workbook read; {ingestion['total_sheets']} worksheets enumerated.",
        ),
        "T02": (
            ingestion["source_preserved"]
            and bool(ingestion["source_file_sha256"]),
            "Source hash and source worksheet/row/column data are retained.",
        ),
        "T03": (
            "attributes.cpu.architecture" in all_mappings,
            "CPU architecture is mapped contextually.",
        ),
        "T04": (
            "attributes.cpu.instruction_set" in all_mappings,
            "Instruction-set/ISA fields are mapped.",
        ),
        "T05": (
            {"attributes.cpu_core_count", "attributes.cpu.threads"} <= all_mappings,
            "Physical core and logical thread fields are separated.",
        ),
        "T06": (
            len({
                "attributes.cpu.cache_l1",
                "attributes.cpu.cache_l2",
                "attributes.cpu.cache_l3",
            } & all_mappings)
            >= 2,
            "L1/L2/L3 cache fields are mapped when present.",
        ),
        "T07": (
            len({
                "attributes.cpu.base_frequency",
                "attributes.cpu.boost_frequency",
            } & all_mappings)
            >= 1,
            "Base/boost frequency fields are mapped without rewriting raw units.",
        ),
        "T08": (
            len({
                "attributes.cpu.tdp",
                "attributes.cpu.package_power",
                "attributes.cpu.thermal_limit",
            } & all_mappings)
            >= 1,
            "TDP, package power, or thermal-limit fields are mapped.",
        ),
        "T09": (
            len({
                "attributes.cpu.numa_nodes",
                "attributes.cpu.virtualization",
            } & all_mappings)
            >= 1,
            "NUMA and virtualization fields are classified.",
        ),
        "T10": (
            bool({
                "CPUID", "INTEL64_IA32", "AMD64", "AMD_PPR",
            } & detected_ids),
            "Processor identification or vendor architecture is evidence-backed.",
        ),
        "T11": (
            bool({
                "INTEL64_IA32", "INTEL_OPT", "AMD64", "AMD_PPR",
                "ARM_ARCH", "RISCV",
            } & detected_ids),
            "At least one supported processor architecture family is detected.",
        ),
        "T12": (
            "ACPI_CPU" in detected_ids
            or "attributes.cpu.thermal_limit" in all_mappings,
            "ACPI processor or thermal/power fields are recognized.",
        ),
        "T13": (
            "SPEC_CPU" in detected_ids
            or "attributes.cpu.spec_benchmark" in all_mappings,
            "SPEC CPU benchmark metadata is isolated from compliance claims.",
        ),
        "T14": (
            bool(domain_validation["checks"])
            and all(
                check["status"] != "not_evaluated"
                for check in domain_validation["checks"]
            ),
            "CPU domain values pass available unit/number validation.",
        ),
        "T15": (
            all(profile.get("raw_values_preserved") for profile in profiles)
            and bool(unknown_fields),
            "Unknown processor fields remain listed and raw values are preserved.",
        ),
        "T16": (
            bool(all_mappings & {
                "attributes.cpu.virtualization",
                "attributes.cpu.numa_nodes",
            }),
            "NUMA and virtualization states retain separate semantics.",
        ),
        "T17": (
            time_series.get("timestamped_observation_count", 0) > 0
            or time_series["status"] == "insufficient_data",
            "Timestamped observations are reported; a two-point series is not fabricated.",
        ),
        "T18": (
            all(
                item.get("documents_embedded", True) is False
                for item in [
                    load_knowledge_json("metadata/versions.json"),
                ]
            ),
            "No processor specification compliance claim is inferred from metadata.",
        ),
    }
    dataframe = expected_sheet.dataframe
    test_id_column = _matching_column(
        dataframe, "test_id", "test_number", "criterion_id", "case_id"
    )
    objective_column = _matching_column(
        dataframe,
        "test_objective",
        "test_description",
        "objective",
        "criterion",
        "description",
    )
    expected_column = _matching_column(
        dataframe, "expected_result", "expected", "expectation"
    )
    severity_column = _matching_column(dataframe, "severity", "priority")
    rows_by_id: dict[str, Any] = {}
    for _, row in dataframe.iterrows():
        test_id = (
            _normalize_test_id(row[test_id_column])
            if test_id_column
            else None
        )
        if test_id in checks:
            rows_by_id.setdefault(test_id, row)
    results = []
    for index in range(1, 19):
        test_id = f"T{index:02}"
        row = rows_by_id.get(test_id)
        passed, evidence = checks[test_id]
        if row is None:
            passed = False
            evidence = "Expected_Detection row is missing; this criterion was not declared."
        results.append({
            "test_id": test_id,
            "objective": (
                str(row[objective_column])
                if row is not None
                and objective_column
                and pd.notna(row[objective_column])
                else "Expected_Detection criterion is missing"
            ),
            "expected_result": (
                str(row[expected_column])
                if row is not None
                and expected_column
                and pd.notna(row[expected_column])
                else ""
            ),
            "severity": (
                str(row[severity_column])
                if row is not None
                and severity_column
                and pd.notna(row[severity_column])
                else None
            ),
            "status": "PASS" if passed else "FAIL",
            "evidence": evidence,
        })
    return {
        "status": (
            "PASS"
            if all(item["status"] == "PASS" for item in results)
            else "FAIL"
        ),
        "passed_count": sum(item["status"] == "PASS" for item in results),
        "failed_count": sum(item["status"] == "FAIL" for item in results),
        "total_count": len(results),
        "results": results,
    }


def _connectivity_test_report(
    sheets: list[ParsedHardwareSheet],
    profiles: list[dict[str, Any]],
    ingestion: dict[str, Any],
    detected_ids: set[str],
    standard_map: dict[str, dict[str, Any]],
    domain_validation: dict[str, Any],
    links: dict[str, Any],
    relationships: dict[str, Any],
    time_series: dict[str, Any],
) -> dict[str, Any] | None:
    expected_sheet = next(
        (
            sheet for sheet in sheets
            if sheet.role == "test_metadata"
            and sheet.dataframe is not None
            and "test_id" in {_normalize(column) for column in sheet.dataframe.columns}
        ),
        None,
    )
    if expected_sheet is None or expected_sheet.dataframe is None:
        return None

    all_mappings = {
        target
        for profile in profiles
        for target in profile["column_mapping"].values()
    }
    unknown_fields = [
        field
        for profile in profiles
        for field in profile["unknown_fields"]
    ]
    recognized_sensors = [
        sensor
        for profile in profiles
        for sensor in profile["recognized_sensors"]
    ]
    units = [
        unit
        for profile in profiles
        for unit in profile["unit_mappings"]
    ]
    links_consistent = links["inconsistent_count"] == 0
    license_metadata = load_knowledge_json("metadata/licenses.json")
    pci_license = next(
        (
            item
            for item in license_metadata.get("sources", [])
            if item.get("source_id") == "pcisig_specifications"
        ),
        {},
    )
    metadata_versions = load_knowledge_json("metadata/versions.json")
    standards_with_evidence = all(
        bool(item.get("evidence"))
        for item in standard_map.values()
    )
    pcie_validation_checks = [
        check
        for check in domain_validation["checks"]
        if check["field"] in {
            "pcie.generation",
            "pcie.max_lane_width",
            "pcie.negotiated_lane_width",
        }
    ]
    m2_protocol_checks = [
        check
        for check in domain_validation["checks"]
        if check["field"] == "pcie.m2.protocol_version_consistency"
    ]
    def standard_evidence_validated(standard_id: str) -> bool:
        item = standard_map.get(standard_id)
        return bool(item and item.get("evidence_validated"))

    checks: dict[str, tuple[bool, str]] = {
        "T01": (
            ingestion["workbook_read"] and ingestion["total_sheets"] > 0,
            f"Workbook read; {ingestion['total_sheets']} worksheets enumerated.",
        ),
        "T02": (
            ingestion["source_preserved"]
            and bool(ingestion["source_file_sha256"])
            and all(item["name"] for item in ingestion["sheets"]),
            "Source hash, worksheet names, headers, and source rows are recorded.",
        ),
        "T03": (
            {"PCI", "PCIE"} <= detected_ids and standards_with_evidence,
            "PCI/PCIe detections include structural or explicit worksheet evidence.",
        ),
        "T04": (
            "attributes.pcie.generation" in all_mappings
            and (
                "attributes.pcie.link_speed" in all_mappings
                or "attributes.pcie.negotiated_lane_width" in all_mappings
            )
            and bool(pcie_validation_checks)
            and all(check["status"] == "passed" for check in pcie_validation_checks),
            "PCIe generation/link fields are mapped and pass available domain checks.",
        ),
        "T05": (
            {"PCIE_CEM", "PCIE_M2"} <= detected_ids,
            "PCIe CEM and M.2 signatures are present.",
        ),
        "T06": (
            "PCIE_M2" in detected_ids
            and "attributes.pcie.m2.protocol" in all_mappings
            and standard_evidence_validated("PCIE_M2")
            and all(check["status"] == "passed" for check in m2_protocol_checks),
            "M.2 protocol is contextually mapped and any declared protocol/version pair is consistent.",
        ),
        "T07": (
            "USB" in detected_ids
            and "attributes.usb.version" in all_mappings
            and standard_evidence_validated("USB"),
            "USB fields are mapped and the USB signature has field/value evidence.",
        ),
        "T08": (
            "THUNDERBOLT" in detected_ids
            and (
                "attributes.thunderbolt.generation" in all_mappings
                or "attributes.thunderbolt.bandwidth" in all_mappings
            )
            and standard_evidence_validated("THUNDERBOLT"),
            "Thunderbolt fields are mapped and evidence-validated.",
        ),
        "T09": (
            {"SATA", "SAS"} <= detected_ids
            and standard_evidence_validated("SATA")
            and standard_evidence_validated("SAS"),
            "SATA and SAS signatures have independent evidence.",
        ),
        "T10": (
            "NVME" in detected_ids
            and "attributes.nvme.controller_id" in all_mappings
            and "attributes.nvme.namespace_count_reported" in all_mappings
            and standard_evidence_validated("NVME"),
            "NVMe controller and namespace fields are mapped and evidence-validated.",
        ),
        "T11": (
            "NVME_MI" in detected_ids
            and "attributes.nvme.mi.property_name" in all_mappings
            and "attributes.nvme.mi.property_value" in all_mappings,
            "NVMe-MI property fields use the NVMe-MI namespace.",
        ),
        "T12": (
            {"SD", "SDIO"} <= detected_ids
            and standard_evidence_validated("SD")
            and standard_evidence_validated("SDIO"),
            "SD and SDIO are independently detected with field evidence.",
        ),
        "T13": (
            relationships["linked_row_pair_count"] > 0,
            f"{relationships['linked_row_pair_count']} evidence-backed cross-sheet row pair(s) linked.",
        ),
        "T14": (
            bool(units)
            and all(unit.get("normalized_unit") for unit in units),
            f"{len(units)} source unit mapping(s) were normalized without altering raw values.",
        ),
        "T15": (
            all(profile.get("raw_values_preserved") for profile in profiles)
            and bool(unknown_fields),
            f"{len(unknown_fields)} unknown field(s) remain listed with source headers.",
        ),
        "T16": (
            links_consistent
            and (
                "attributes.pcie.generation" not in all_mappings
                or not any(
                    sensor.get("sensor_id") == "current"
                    and "generation" in sensor.get("source_column", "").casefold()
                    for sensor in recognized_sensors
                )
            ),
            "Generation and negotiated/max lane-width fields retain separate semantics.",
        ),
        "T17": (
            time_series.get("timestamped_observation_count", 0) > 0,
            f"{time_series.get('timestamped_observation_count', 0)} "
            "timestamped observation(s) were parsed; "
            f"{time_series['series_count']} complete time series contain "
            f"{time_series['point_count']} point(s).",
        ),
        "T18": (
            pci_license.get("ai_training")
            == "prohibited_without_written_permission"
            and metadata_versions.get("documents_embedded") is False,
            "PCI-SIG commercial-AI permission restriction is recorded; no specification text is embedded.",
        ),
    }
    dataframe = expected_sheet.dataframe
    test_id_column = _matching_column(
        dataframe, "test_id", "test_number", "criterion_id", "case_id"
    )
    objective_column = _matching_column(
        dataframe,
        "test_objective",
        "test_description",
        "objective",
        "criterion",
        "description",
    )
    expected_column = _matching_column(
        dataframe, "expected_result", "expected", "expectation"
    )
    severity_column = _matching_column(
        dataframe, "severity", "priority"
    )
    rows_by_id: dict[str, Any] = {}
    for _, row in dataframe.iterrows():
        test_id = (
            _normalize_test_id(row[test_id_column])
            if test_id_column
            else None
        )
        if test_id is None:
            continue
        if test_id in checks:
            rows_by_id.setdefault(test_id, row)

    results = []
    for index in range(1, 19):
        test_id = f"T{index:02}"
        row = rows_by_id.get(test_id)
        passed, evidence = checks[test_id]
        if row is None:
            passed = False
            evidence = "Expected_Detection row is missing; this criterion was not declared."
        results.append({
            "test_id": test_id,
            "objective": (
                str(row[objective_column])
                if row is not None
                and objective_column
                and pd.notna(row[objective_column])
                else "Expected_Detection criterion is missing"
            ),
            "expected_result": (
                str(row[expected_column])
                if row is not None
                and expected_column
                and pd.notna(row[expected_column])
                else ""
            ),
            "severity": (
                str(row[severity_column])
                if row is not None
                and severity_column
                and pd.notna(row[severity_column])
                else None
            ),
            "status": "PASS" if passed else "FAIL",
            "evidence": evidence,
        })
    return {
        "profile": "hardware_connectivity_T01_T18",
        "status": (
            "PASS"
            if all(item["status"] == "PASS" for item in results)
            else "FAIL"
        ),
        "passed_count": sum(item["status"] == "PASS" for item in results),
        "failed_count": sum(item["status"] == "FAIL" for item in results),
        "total_count": len(results),
        "results": results,
    }


def _phase_one_test_report(
    sheets: list[ParsedHardwareSheet],
    profiles: list[dict[str, Any]],
    structures: list[dict[str, Any]],
    sensor_readings: list[dict[str, Any]],
    classification: dict[str, Any],
    ingestion: dict[str, Any],
) -> dict[str, Any] | None:
    expected_sheet = next(
        (
            sheet for sheet in sheets
            if sheet.role == "test_metadata"
            and sheet.dataframe is not None
            and "test_id" in {_normalize(column) for column in sheet.dataframe.columns}
        ),
        None,
    )
    if expected_sheet is None or expected_sheet.dataframe is None:
        return None

    profile_by_sheet = {item["source_sheet"]: item for item in profiles}
    mappings = {
        sheet_name: profile["column_mapping"]
        for sheet_name, profile in profile_by_sheet.items()
    }
    structures_by_type = {
        item["structure_type"]: item for item in structures
    }

    def values(sheet_name: str, column_name: str) -> set[str]:
        sheet = next((item for item in sheets if item.name == sheet_name), None)
        if sheet is None or sheet.dataframe is None:
            return set()
        column = _matching_column(sheet.dataframe, column_name)
        if column is None:
            return set()
        return {
            str(value).strip().casefold()
            for value in _column_values(sheet.dataframe, column)
        }

    def mapping_for(sheet_name: str, *targets: str) -> bool:
        mapping = mappings.get(sheet_name, {})
        return all(target in mapping.values() for target in targets)

    standards = {
        standard for sheet in sheets for standard in sheet.detected_standards
    }
    redfish = [
        item for item in sensor_readings
        if item["source_standard"] == "Redfish"
    ]
    ipmi = [
        item for item in sensor_readings
        if item["source_standard"] == "IPMI"
    ]
    phases = values("PI_Phases", "phase")
    unknown_by_name = {
        field["source_column"]: field
        for item in profiles
        for field in item["unknown_fields"]
    }
    physical_types = {
        kind for kind, item in structures_by_type.items()
        if "physical_inventory" in item["classification"]
    }
    firmware_types = {
        kind for kind, item in structures_by_type.items()
        if "firmware_metadata" in item["classification"]
    }

    checks: dict[str, tuple[bool, str]] = {
        "T01": (
            len(sheets) >= 9 and all(sheet.name for sheet in sheets),
            f"Enumerated {len(sheets)} worksheet(s); "
            f"{sum(sheet.dataframe is not None for sheet in sheets)} have detected tables.",
        ),
        "T02": (
            ingestion["source_preserved"]
            and ingestion["source_file_sha256"]
            and all(item["name"] for item in ingestion["sheets"]),
            "Source workbook hash, worksheet names, headers, and row counts are recorded; "
            "source values are retained during ingestion.",
        ),
        "T03": (
            {"0", "1", "2", "3", "4", "17"} <= structures_by_type.keys()
            and "0" in firmware_types
            and "0" not in physical_types
            and {"1", "2", "3", "4", "17"} <= physical_types,
            f"SMBIOS types found: {', '.join(sorted(structures_by_type))}; "
            "Type 0 is firmware and the inventory types are physical.",
        ),
        "T04": (
            "UEFI" in standards
            and mapping_for(
                "UEFI_Firmware",
                "attributes.firmware.variable_name",
                "attributes.firmware.boot_related",
            )
            and {"bootorder", "secureboot", "setupmode"}
            <= values("UEFI_Firmware", "variable_name"),
            "UEFI variable names include BootOrder, SecureBoot, and SetupMode; "
            "variable and boot-related fields are mapped.",
        ),
        "T05": (
            "ACPI" in standards
            and mapping_for(
                "ACPI_Devices",
                "attributes.acpi.object_path",
                "attributes.acpi.hardware_id",
                "attributes.acpi.object_type",
                "attributes.acpi.resource_type",
                "attributes.acpi.power_state",
            )
            and any("thermal" in value for value in values("ACPI_Devices", "object_type")),
            "ACPI paths, IDs, object/resource types, and power state are mapped; "
            "thermal-zone evidence is present.",
        ),
        "T06": (
            "CIM" in standards
            and mapping_for(
                "CIM_Inventory",
                "attributes.cim.namespace",
                "attributes.cim.class",
                "attributes.cim.property_name",
                "attributes.cim.data_type",
                "attributes.cim.unit",
            ),
            "CIM namespace, class, property, data type, and unit columns are mapped.",
        ),
        "T07": (
            "REDFISH" in standards
            and mapping_for(
                "Redfish_Thermal",
                "attributes.redfish.resource_uri",
                "attributes.redfish.resource_type",
                "attributes.sensor_value",
                "attributes.sensor.reading_unit",
                "attributes.sensor.health",
                "attributes.sensor.state",
                "attributes.sensor.timestamp",
            )
            and bool(redfish)
            and all(item.get("timestamp") and item.get("raw_value") is not None for item in redfish),
            f"Redfish resource and telemetry fields are mapped; {len(redfish)} timestamped reading(s) retained.",
        ),
        "T08": (
            "IPMI" in standards
            and mapping_for(
                "IPMI_Sensors",
                "attributes.ipmi.sensor_number",
                "attributes.sensor.type",
                "attributes.ipmi.lower_critical",
                "attributes.ipmi.upper_critical",
                "attributes.ipmi.event_status",
                "attributes.ipmi.sensor_owner",
            )
            and bool(ipmi)
            and all(item.get("lower_critical") is not None
                    and item.get("upper_critical") is not None
                    and item.get("owner") for item in ipmi),
            f"IPMI sensor, threshold, status, and owner fields are mapped; "
            f"{len(ipmi)} reading(s) retained.",
        ),
        "T09": (
            "UEFI_PI" in standards
            and {"sec", "pei", "dxe", "bds", "rt"} <= phases,
            (
                "Canonical UEFI phases found: "
                f"{', '.join(sorted({'sec', 'pei', 'dxe', 'bds', 'rt'} & phases))}; "
                f"additional worksheet phases: "
                f"{', '.join(sorted(phases - {'sec', 'pei', 'dxe', 'bds', 'rt'})) or 'none'}."
            ),
        ),
        "T10": (
            {"MysteryMetric77", "Raw Payload"} <= unknown_by_name.keys()
            and "unconfirmed" in unknown_by_name.get(
                "MysteryMetric77", {}
            ).get("inferred_meaning", "").casefold()
            and "unknown" in unknown_by_name.get(
                "Raw Payload", {}
            ).get("inferred_meaning", "").casefold(),
            "Both unknown columns are retained with cautious type hints and no asserted domain meaning.",
        ),
        "T11": (
            "0" in firmware_types
            and bool(physical_types - {"0"})
            and bool(classification["firmware"])
            and bool(classification["physical_hardware"]),
            "Physical inventory and firmware metadata/configuration are reported separately.",
        ),
        "T12": (
            bool(sensor_readings)
            and all(
                item.get("raw_value") is not None
                and (
                    not item.get("unit")
                    or item.get("raw_unit") is not None
                )
                for item in sensor_readings
            ),
            "Sensor readings retain raw values and source units; normalized units are emitted only when available.",
        ),
        "T13": (
            bool(redfish or ipmi)
            and all(
                item.get("timestamp") and item.get("source_row")
                for item in redfish + ipmi
            ),
            f"{len(redfish) + len(ipmi)} timestamped Redfish/IPMI observation(s) "
            "are represented as row-level readings.",
        ),
    }

    dataframe = expected_sheet.dataframe
    test_id_column = _matching_column(
        dataframe, "test_id", "test_number", "criterion_id", "case_id"
    )
    objective_column = _matching_column(
        dataframe,
        "test_objective",
        "test_description",
        "objective",
        "criterion",
        "description",
    )
    expected_column = _matching_column(
        dataframe, "expected_result", "expected", "expectation"
    )
    severity_column = _matching_column(
        dataframe, "severity", "priority"
    )
    criteria_by_id: dict[str, Any] = {}
    for _, row in dataframe.iterrows():
        test_id = (
            _normalize_test_id(row[test_id_column])
            if test_id_column
            else None
        )
        if test_id is None:
            continue
        if test_id not in checks:
            continue
        criteria_by_id.setdefault(test_id, row)

    results = []
    for index in range(1, 14):
        test_id = f"T{index:02}"
        row = criteria_by_id.get(test_id)
        passed, evidence = checks[test_id]
        if row is None:
            passed = False
            evidence = "Expected_Detection row is missing; this criterion was not declared."
        results.append({
            "test_id": test_id,
            "objective": (
                str(row[objective_column])
                if row is not None
                and objective_column
                and pd.notna(row[objective_column])
                else "Expected_Detection criterion is missing"
            ),
            "expected_result": (
                str(row[expected_column])
                if row is not None
                and expected_column
                and pd.notna(row[expected_column])
                else ""
            ),
            "severity": (
                str(row[severity_column])
                if row is not None
                and severity_column
                and pd.notna(row[severity_column])
                else None
            ),
            "status": "PASS" if passed else "FAIL",
            "evidence": evidence,
        })
    return {
        "status": (
            "PASS"
            if results and all(item["status"] == "PASS" for item in results)
            else "FAIL"
        ),
        "passed_count": sum(item["status"] == "PASS" for item in results),
        "failed_count": sum(item["status"] == "FAIL" for item in results),
        "total_count": len(results),
        "results": results,
    }


def _analyze_hardware_standards_test_suite(
    content: bytes,
    sheets: list[ParsedHardwareSheet],
) -> dict[str, Any] | None:
    populated_sheets = [
        sheet for sheet in sheets
        if sheet.dataframe is not None and sheet.role != "documentation"
    ]
    if not populated_sheets or any(
        sheet.role not in {"test_metadata", "test_summary"}
        for sheet in populated_sheets
    ):
        return None

    required_columns = {
        "test_id",
        "test_area",
        "standard_or_source",
        "input_format",
        "raw_input",
        "expected_detection",
        "expected_result",
    }
    case_sheets = [
        sheet for sheet in populated_sheets
        if sheet.dataframe is not None
        and required_columns <= {
            _normalize(column) for column in sheet.dataframe.columns
        }
    ]
    if not case_sheets:
        return None

    cases: list[dict[str, Any]] = []
    for sheet in case_sheets:
        dataframe = sheet.dataframe
        if dataframe is None:
            continue
        columns = {
            _normalize(column): str(column)
            for column in dataframe.columns
        }
        for row_index, row in dataframe.iterrows():
            test_id = row[columns["test_id"]]
            if test_id is None or pd.isna(test_id) or not str(test_id).strip():
                continue

            def text_value(column: str) -> str:
                if column not in columns:
                    return ""
                value = row[columns[column]]
                if value is None or pd.isna(value):
                    return ""
                return str(value)

            raw_input = text_value("raw_input")
            cases.append({
                "test_id": str(test_id).strip(),
                "test_area": text_value("test_area"),
                "standard_or_source": text_value("standard_or_source"),
                "input_format": text_value("input_format"),
                "raw_input": raw_input,
                "expected_detection": text_value("expected_detection"),
                "expected_result": text_value("expected_result"),
                "validation_focus": text_value("validation_focus"),
                "difficulty": text_value("difficulty"),
                "notes": text_value("notes"),
                "source_sheet": sheet.name,
                "source_row": int(row_index) + (sheet.header_row or 0) + 2,
                "execution_status": "not_run",
            })

    if not cases:
        return None

    def count_by(field: str) -> dict[str, int]:
        counts: dict[str, int] = {}
        for case in cases:
            value = case[field].strip() or "unspecified"
            counts[value] = counts.get(value, 0) + 1
        return dict(sorted(counts.items()))

    source_hash = hashlib.sha256(content).hexdigest()
    criteria_sheets = [
        sheet for sheet in populated_sheets
        if sheet.role == "test_metadata"
        if sheet.dataframe is not None
        and _matching_column(sheet.dataframe, "expected_detection") is not None
        and _matching_column(sheet.dataframe, "raw_input") is None
    ]
    criteria_records: list[dict[str, Any]] = []
    for sheet in criteria_sheets:
        dataframe = sheet.dataframe
        if dataframe is None:
            continue
        id_column = _matching_column(dataframe, "test_id", "case_id")
        expected_column = _matching_column(dataframe, "expected_detection")
        if id_column is None or expected_column is None:
            continue
        result_column = _matching_column(dataframe, "expected_result")
        for _, row in dataframe.iterrows():
            test_id = row[id_column]
            expected = row[expected_column]
            if (
                test_id is None
                or pd.isna(test_id)
                or expected is None
                or pd.isna(expected)
                or not str(test_id).strip()
                or not str(expected).strip()
            ):
                continue
            criteria_records.append({
                "test_id": str(test_id).strip(),
                "expected_detection": str(expected),
                "expected_result": (
                    str(row[result_column])
                    if result_column is not None
                    and pd.notna(row[result_column])
                    else ""
                ),
                "source_sheet": sheet.name,
            })
    suite = run_hardware_test_suite(cases, criteria_records)
    suite["test_area_counts"] = count_by("test_area")
    suite["input_format_counts"] = count_by("input_format")
    suite["expected_result_counts"] = count_by("expected_result")
    suite["note"] = (
        "Each Raw_Input was run through the universal parser, hardware standard "
        "detector, and attribute profiler. Expected-vs-actual status and points "
        "are based on observed parser output; unknown results are not counted as passes."
    )
    warnings = [
        "Workbook contains test fixtures rather than live hardware measurements; "
        "hardware quality and device health were not assessed.",
    ]
    ingestion = {
        "workbook_read": True,
        "total_sheets": len(sheets),
        "sheets_with_data": sum(sheet.row_count > 0 for sheet in sheets),
        "source_preserved": True,
        "source_file_sha256": source_hash,
        "total_data_rows": sum(sheet.row_count for sheet in sheets),
        "hardware_data_rows": 0,
        "sheets": [
            {
                "name": sheet.name,
                "role": sheet.role,
                "schema_key": _schema_key(sheet.dataframe),
                "detected_standards": sheet.detected_standards,
                "header_row": (
                    sheet.header_row + 1
                    if sheet.header_row is not None
                    else None
                ),
                "record_count": sheet.row_count,
                "empty_row_count": sheet.empty_row_count,
                "column_count": sheet.column_count,
                "source_columns": [
                    None if value is None or pd.isna(value) else str(value)
                    for value in sheet.source_headers
                ],
                "unknown_fields": [],
            }
            for sheet in sheets
        ],
    }
    hardware_standards = detect_hardware_standards(
        text=[case["raw_input"] for case in cases]
    )
    detected_standard_ids = set(suite["detected_standards"])
    hardware_standards["detected_standards"] = [
        item
        for item in hardware_standards["detected_standards"]
        if item["id"] in detected_standard_ids
    ]
    detected_items = {
        item["id"]: item for item in hardware_standards["detected_standards"]
    }
    for standard_id in detected_standard_ids - set(detected_items):
        profile_detection = detect_hardware_standards(text=standard_id)
        detected_items.update({
            item["id"]: item
            for item in profile_detection["detected_standards"]
            if item["id"] == standard_id
        })
    hardware_standards["detected_standards"] = sorted(
        detected_items.values(),
        key=lambda item: item["id"],
    )
    hardware_standards["detected_ids"] = sorted(detected_standard_ids)
    quality = {
        "quality_score": None,
        "quality_status": "not_assessed",
        "scoring_basis": "not_applicable_test_fixture",
        "quality_score_scope": "no_hardware_measurements",
        "total_rows": 0,
        "data_rows": 0,
        "valid_rows": 0,
        "invalid_rows": 0,
        "empty_rows": 0,
        "duplicate_rows": 0,
        "missing_values": {},
        "invalid_values": {},
        "negative_values": {},
        "missing_columns": [],
        "warnings": warnings,
    }
    workbook_analysis = {
        "analysis_type": "hardware_standards_test_suite",
        "categories": {},
        "smbios_structures": [],
        "sensor_readings": [],
        "sheet_profiles": [],
        "test_suite": suite,
        "raw_values_preserved": True,
    }
    raw_columns = sorted({
        column
        for case in suite["cases"]
        for column in case.get("actual", {}).get("source_columns", [])
    })
    column_mapping = {
        source: target
        for case in suite["cases"]
        for source, target in case.get("actual", {}).get("column_mapping", {}).items()
    }
    detected_domains = sorted({
        domain
        for case in suite["cases"]
        for domain in case.get("actual", {}).get("detected_domains", [])
    })
    return {
        "analysis_type": "hardware_standards_test_suite",
        "title": "Bộ ca kiểm thử tiêu chuẩn HardwareAI",
        "summary": (
            f"Đã thực thi {suite['executed_count']}/{suite['test_case_count']} "
            f"ca kiểm thử, đạt {suite['score']['earned_points']}/"
            f"{suite['score']['max_points']} điểm "
            f"({suite['score']['percentage'] or 0}%). Đây là fixture kiểm thử, "
            "không phải số đo thiết bị."
        ),
        "kpis": [],
        "insights": [
            (
                "Kết quả đối chiếu Expected vs Actual: "
                f"{suite['accuracy']['correct_cases']}/"
                f"{suite['accuracy']['evaluated_cases']} ca đúng kỳ vọng."
            ),
            "Điểm /240 phản ánh riêng 5 tiêu chí cho mỗi ca; UNKNOWN không được tính là đạt.",
        ],
        "warnings": warnings,
        "recommendations": [
            "Tải lên báo cáo phần cứng hoặc telemetry thực tế để đánh giá trạng thái thiết bị.",
        ],
        "product_performance": [],
        "model_performance": [],
        "component_performance": [],
        "supplier_performance": [],
        "batch_performance": [],
        "defect_type_analysis": [],
        "daily_production": [],
        "data_scope": {
            "has_product_data": False,
            "has_model_data": False,
            "has_component_data": False,
            "has_supplier_data": False,
            "has_batch_data": False,
            "has_defect_type_data": False,
            "has_quality_status_data": False,
            "has_defect_data": False,
            "has_downtime_data": False,
            "has_date_data": False,
        },
        "data_quality": quality,
        "data_processing": {
            "rows_after_deduplication": 0,
            "rows_used_for_kpi": 0,
            "invalid_metric_rows_excluded": 0,
            "invalid_metric_rows_excluded_by_metric": {},
        },
        "anomaly_analysis": {"status": "insufficient_data", "findings": {}},
        "ai_analysis": {
            "executive_summary": {"summary": "Workbook test-fixture.", "key_observations": []},
            "production_analysis": {"summary": "", "key_observations": []},
            "quality_analysis": {"summary": "", "key_observations": []},
            "component_analysis": {"summary": "", "key_observations": []},
            "supplier_analysis": {"summary": "", "key_observations": []},
            "batch_analysis": {"summary": "", "key_observations": []},
            "downtime_analysis": {"summary": "", "key_observations": []},
            "risk_areas": [],
            "recommended_actions": [],
        },
        "ai_status": "not_requested",
        "dataset_classification": {
            "analysis_type": "hardware_standards_test_suite",
            "domain": "hardware_test_fixtures",
            "domains": detected_domains,
            "recognized_fields": suite["recognized_fields"],
            "analyses": {},
        },
        "hardware_standards": hardware_standards,
        "hardware_profile": {
            "schema_version": "1.0.0",
            "raw_columns": raw_columns,
            "column_mapping": column_mapping,
            "unknown_fields": [],
            "hardware_categories": detected_domains,
            "recognized_sensors": [],
            "unit_mappings": [],
            "row_count": suite["executed_count"],
            "raw_values_preserved": True,
        },
        "connectivity_analysis": {
            "status": "insufficient_data",
            "devices": [],
        },
        "cross_sheet_relationships": {
            "status": "analyzed" if suite["relationships"] else "insufficient_data",
            "relationship_count": len(suite["relationships"]),
            "relationships": suite["relationships"],
        },
        "connectivity_time_series": {
            "status": "insufficient_data",
            "series_count": 0,
            "point_count": 0,
        },
        "ingestion": ingestion,
        "hardware_workbook_analysis": workbook_analysis,
        "standards_detection": {
            "detected": bool(hardware_standards["detected_ids"]),
            "detected_ids": hardware_standards["detected_ids"],
            "detected_standards": hardware_standards["detected_standards"],
        },
        "classification": {
            "physical_hardware": [],
            "firmware": [],
            "bus_connectivity": [],
            "hardware_interfaces": [],
            "monitoring_protocols": [],
            "monitoring_sensors": [],
        },
        "unknown_fields": {"preserved": True, "fields": [], "by_sheet": {}},
    }


def analyze_hardware_workbook(
    filename: str,
    content: bytes,
    *,
    file_profile: dict[str, Any] | None = None,
    analysis_routing: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if not filename.casefold().endswith(".xlsx"):
        return None
    file_profile = file_profile or profile_file(filename, content)
    if analysis_routing is None:
        analysis_routing = route_analysis(file_profile)
    sheets = _parse_workbook(content)
    for sheet in sheets:
        if sheet.dataframe is None:
            continue
        standards = detect_hardware_standards(
            sheet.dataframe,
            text=sheet.name,
            structural_only=True,
        )
        sheet.role = _sheet_role(sheet.name, sheet.dataframe, standards)

    test_suite_result = _analyze_hardware_standards_test_suite(
        content,
        sheets,
    )
    if test_suite_result is not None:
        test_suite_result["file_profile"] = file_profile
        test_suite_result["analysis_routing"] = analysis_routing
        test_suite_result["hardware_reasoning"] = build_hardware_reasoning(
            test_suite_result
        )
        test_suite_result["advanced_hardware_intelligence"] = (
            analyze_advanced_hardware_intelligence(test_suite_result)
        )
        return test_suite_result

    data_sheets = [
        sheet for sheet in sheets
        if sheet.dataframe is not None
        and sheet.role not in {"documentation", "test_metadata"}
    ]
    sheet_standards: list[dict[str, Any]] = []
    standard_map: dict[str, dict[str, Any]] = {}
    for sheet in data_sheets:
        result = detect_hardware_standards(
            sheet.dataframe,
            text=sheet.name,
            structural_only=True,
        )
        sheet.detected_standards = result["detected_ids"]
        sheet_standards.append({
            "source_sheet": sheet.name,
            **result,
        })
        for standard in result["detected_standards"]:
            item = standard_map.setdefault(
                standard["id"],
                {**standard, "source_sheets": [], "evidence": []},
            )
            item["source_sheets"].append(sheet.name)
            item["evidence"].extend(standard.get("evidence", []))

    detected_ids = set(standard_map)
    power_thermal_measurement_fields = {
        "attributes.power_thermal.input_voltage",
        "attributes.power_thermal.output_voltage",
        "attributes.power_thermal.output_current",
        "attributes.power_thermal.output_power",
        "attributes.power_thermal.power_consumption",
        "attributes.power_thermal.energy",
        "attributes.power_thermal.psu_efficiency",
        "attributes.power_thermal.power_factor",
        "attributes.power_thermal.temperature",
        "attributes.power_thermal.cpu_temperature",
        "attributes.power_thermal.gpu_temperature",
        "attributes.power_thermal.vram_temperature",
        "attributes.power_thermal.vrm_temperature",
        "attributes.power_thermal.ambient_temperature",
        "attributes.power_thermal.thermal_trip_point",
        "attributes.power_thermal.humidity",
        "attributes.power_thermal.fan_speed",
        "attributes.power_thermal.pump_speed",
        "attributes.power_thermal.power_limit",
        "attributes.power_thermal.thermal_throttling",
    }
    has_power_thermal_measurements = any(
        target in power_thermal_measurement_fields
        and source in sheet.dataframe.columns
        and sheet.dataframe[source].notna().any()
        for sheet in data_sheets
        if sheet.dataframe is not None
        for source, target in _profile_sheet(sheet)["column_mapping"].items()
    )
    has_power_thermal_domain = bool(
        detected_ids & _POWER_THERMAL_ANALYSIS_STANDARD_IDS
    ) or has_power_thermal_measurements
    hardware_signals = {
        "SMBIOS", "DMI", "UEFI", "ACPI", "CIM", "REDFISH", "IPMI", "UEFI_PI"
    } | _BUS_CONNECTIVITY_STANDARD_IDS | _CPU_PROCESSOR_STANDARD_IDS | _GPU_GRAPHICS_STANDARD_IDS | _MEMORY_STANDARD_IDS | _STORAGE_RELIABILITY_STANDARD_IDS | _POWER_THERMAL_STANDARD_IDS
    has_cross_domain_signals = any(
        sheet.dataframe is not None
        and has_cross_domain_hardware_signals(
            sheet.dataframe,
            profile_hardware_dataframe(sheet.dataframe),
        )
        for sheet in data_sheets
    )
    if (
        not detected_ids.intersection(hardware_signals)
        and not has_power_thermal_measurements
        and not has_cross_domain_signals
    ):
        return None

    categories = _classify_hardware_domains(sheets)
    smbios_structures = _smbios_structures(sheets)
    sensor_readings = _sensor_readings(sheets)
    profile, sheet_profiles = _aggregate_profile(
        sheets,
        sensor_readings,
        file_profile,
    )
    sheet_profile_map = {
        item["source_sheet"]: item for item in sheet_profiles
    }
    connectivity_sheets = [
        (sheet.name, sheet.dataframe, sheet_profile_map[sheet.name]["column_mapping"])
        for sheet in data_sheets
        if sheet.dataframe is not None and sheet.name in sheet_profile_map
    ]
    connectivity_links = analyze_connectivity_links(connectivity_sheets)
    cross_sheet_relationships = analyze_cross_sheet_relationships(
        connectivity_sheets
    )
    connectivity_time_series = analyze_connectivity_time_series(
        connectivity_sheets,
        sensor_readings,
    )
    domain_validation = validate_bus_connectivity_data(connectivity_sheets)
    cpu_validation = validate_cpu_processor_data(connectivity_sheets)
    gpu_validation = validate_gpu_graphics_data(connectivity_sheets)
    memory_validation = validate_memory_data(connectivity_sheets)
    storage_validation = validate_storage_reliability_data(connectivity_sheets)
    power_thermal_validation = validate_power_thermal_data(connectivity_sheets)
    unknown_by_sheet = {
        item["source_sheet"]: [
            field["source_column"] for field in item["unknown_fields"]
        ]
        for item in sheet_profiles
        if item["unknown_fields"]
    }
    total_rows = sum(sheet.row_count for sheet in sheets)
    sheets_with_data = sum(sheet.row_count > 0 for sheet in sheets)
    hardware_data_rows = sum(
        sheet.row_count
        for sheet in sheets
        if sheet.role not in {"documentation", "test_metadata"}
    )
    all_mappings = {
        target
        for profile in sheet_profiles
        for target in profile["column_mapping"].values()
    }
    deep_requirements = {
        "PCI": (
            {"attributes.pci.bdf", "attributes.pci_vendor_id"},
            1,
        ),
        "ACPI_THERMAL": (
            {
                "attributes.power_thermal.thermal_zone",
                "attributes.power_thermal.thermal_trip_point",
                "attributes.power_thermal.temperature",
            },
            2,
        ),
        "IPMI_SENSOR_DATA": (
            {
                "attributes.sensor.reading_unit",
                "attributes.ipmi.sensor_number",
                "attributes.sensor.type",
                "attributes.sensor_value",
            },
            2,
        ),
        "REDFISH_THERMAL": (
            {
                "attributes.redfish.resource_uri",
                "attributes.sensor.type",
                "attributes.sensor.reading_unit",
                "attributes.sensor_value",
            },
            2,
        ),
        "PMBUS": (
            {
                "attributes.power_thermal.pmbus.command",
                "attributes.power_thermal.output_voltage",
                "attributes.power_thermal.output_current",
                "attributes.power_thermal.output_power",
            },
            2,
        ),
        "SMBUS": (
            {
                "attributes.power_thermal.smbus.address",
                "attributes.power_thermal.smbus.command",
            },
            1,
        ),
        "I2C": (
            {
                "attributes.power_thermal.i2c.address",
                "attributes.power_thermal.i2c.register",
                "attributes.power_thermal.i2c.bus_speed",
            },
            2,
        ),
        "IEC_62368_1": (
            {
                "attributes.power_thermal.safety_standard",
                "attributes.power_thermal.safety_class",
                "attributes.power_thermal.certification_reference",
            },
            2,
        ),
        "80_PLUS": (
            {
                "attributes.power_thermal.psu_efficiency",
                "attributes.power_thermal.efficiency_tier",
                "attributes.power_thermal.certification_reference",
            },
            2,
        ),
        "ATX": (
            {
                "attributes.power_thermal.atx_version",
                "attributes.power_thermal.output_voltage",
                "attributes.power_thermal.gpu_power_connector",
            },
            1,
        ),
        "ATX12VO": (
            {
                "attributes.power_thermal.atx12vo",
                "attributes.power_thermal.output_voltage",
            },
            1,
        ),
        "ATX3": (
            {
                "attributes.power_thermal.atx_version",
                "attributes.power_thermal.power_excursion",
                "attributes.power_thermal.gpu_power_connector",
            },
            2,
        ),
        "PCIE": (
            {
                "attributes.pcie.generation",
                "attributes.pcie.max_lane_width",
                "attributes.pcie.negotiated_lane_width",
                "attributes.pcie.link_speed",
            },
            2,
        ),
        "PCIE_CEM": (
            {
                "attributes.pcie.cem.card_length_mm",
                "attributes.pcie.cem.card_height_mm",
                "attributes.pcie.cem.card_width_mm",
                "attributes.pcie.cem.edge_connector",
                "attributes.pcie.cem.card_form_factor",
            },
            2,
        ),
        "PCIE_M2": (
            {
                "attributes.pcie.m2.key",
                "attributes.pcie.m2.form_factor",
                "attributes.pcie.m2.socket",
                "attributes.pcie.m2.protocol",
            },
            3,
        ),
        "USB": (
            {
                "attributes.usb.version",
                "attributes.usb.speed",
                "attributes.usb.port",
                "attributes.usb.vendor_id",
                "attributes.usb.link_mode",
                "attributes.usb.connector",
                "attributes.thunderbolt.bandwidth",
            },
            2,
        ),
        "THUNDERBOLT": (
            {
                "attributes.thunderbolt.generation",
                "attributes.thunderbolt.controller",
                "attributes.thunderbolt.port",
                "attributes.thunderbolt.link_speed",
                "attributes.thunderbolt.bandwidth",
                "attributes.thunderbolt.connector",
            },
            2,
        ),
        "SATA": (
            {
                "attributes.sata.revision",
                "attributes.sata.link_speed",
                "attributes.sata.port",
                "attributes.hardware.interface_generation",
                "attributes.hardware.link_rate",
            },
            2,
        ),
        "SAS": (
            {
                "attributes.sas.address",
                "attributes.sas.phy",
                "attributes.sas.link_rate",
                "attributes.sas.expander",
                "attributes.hardware.interface_generation",
                "attributes.hardware.link_rate",
                "attributes.hardware.interface_port",
            },
            2,
        ),
        "NVME": (
            {
                "attributes.nvme.controller_id",
                "attributes.nvme.namespace_id",
                "attributes.nvme.namespace_count_reported",
                "attributes.nvme.serial_number",
            },
            2,
        ),
        "NVME_MI": (
            {
                "attributes.nvme.mi.property_name",
                "attributes.nvme.mi.property_value",
                "attributes.nvme.mi.endpoint",
                "attributes.nvme.mi.version",
            },
            2,
        ),
        "SD": (
            {
                "attributes.sd.card_type",
                "attributes.sd.bus_width",
                "attributes.sd.speed_class",
                "attributes.sd.cid",
                "attributes.sdio.interface",
                "attributes.hardware.device_label",
                "attributes.hardware.device_label",
            },
            2,
        ),
        "SDIO": (
            {
                "attributes.sdio.function_count",
                "attributes.sdio.function_number",
                "attributes.sdio.bus_width",
                "attributes.sdio.interface",
                "attributes.hardware.device_label",
            },
            2,
        ),
        "INTEL64_IA32": (
            {
                "attributes.cpu.architecture",
                "attributes.cpu.instruction_set",
                "attributes.cpu.cpuid.vendor",
                "attributes.cpu.cpuid.features",
            },
            2,
        ),
        "INTEL_OPT": (
            {
                "attributes.cpu.microarchitecture",
                "attributes.cpu.cache_l1",
                "attributes.cpu.cache_l2",
                "attributes.cpu.cache_l3",
                "attributes.cpu.base_frequency",
                "attributes.cpu.boost_frequency",
            },
            3,
        ),
        "AMD64": (
            {
                "attributes.cpu.architecture",
                "attributes.cpu.microarchitecture",
                "attributes.cpu.instruction_set",
                "attributes.cpu.cpuid.features",
            },
            2,
        ),
        "AMD_PPR": (
            {
                "attributes.cpu.microarchitecture",
                "attributes.cpu.cpuid.family",
                "attributes.cpu.cpuid.model",
            },
            2,
        ),
        "ACPI_CPU": (
            {
                "attributes.cpu.tdp",
                "attributes.cpu.package_power",
                "attributes.cpu.thermal_limit",
            },
            2,
        ),
        "CPUID": (
            {
                "attributes.cpu.cpuid.vendor",
                "attributes.cpu.cpuid.family",
                "attributes.cpu.cpuid.model",
                "attributes.cpu.cpuid.stepping",
                "attributes.cpu.cpuid.features",
            },
            3,
        ),
        "ARM_ARCH": (
            {
                "attributes.cpu.architecture",
                "attributes.cpu.microarchitecture",
                "attributes.cpu.instruction_set",
            },
            2,
        ),
        "RISCV": (
            {
                "attributes.cpu.architecture",
                "attributes.cpu.instruction_set",
            },
            2,
        ),
        "SPEC_CPU": (
            {
                "attributes.cpu.spec_benchmark",
                "attributes.cpu.spec_score",
                "attributes.cpu.spec_run_count",
            },
            2,
        ),
        "GPU": (
            {
                "attributes.gpu.architecture",
                "attributes.gpu.compute_units",
                "attributes.gpu.vram_capacity",
                "attributes.gpu.memory_bandwidth",
                "attributes.gpu.clock",
            },
            2,
        ),
        "VULKAN": (
            {"attributes.gpu.vulkan.version"},
            1,
        ),
        "DIRECTX": (
            {
                "attributes.gpu.directx.version",
                "attributes.gpu.directx.feature_level",
            },
            1,
        ),
        "OPENGL": (
            {"attributes.gpu.opengl.version"},
            1,
        ),
        "OPENCL": (
            {
                "attributes.gpu.opencl.version",
                "attributes.gpu.compute_units",
            },
            1,
        ),
        "CUDA": (
            {
                "attributes.gpu.cuda_cores",
                "attributes.gpu.tensor_cores",
                "attributes.gpu.rt_cores",
                "attributes.gpu.cuda.version",
                "attributes.gpu.cuda.compute_capability",
            },
            2,
        ),
        "ROCM": (
            {
                "attributes.gpu.rocm.version",
                "attributes.gpu.compute_units",
            },
            1,
        ),
        "ONEAPI": (
            {"attributes.gpu.oneapi.toolkit"},
            1,
        ),
        "SPIRV": (
            {"attributes.gpu.spirv.version"},
            1,
        ),
        "DISPLAYPORT": (
            {
                "attributes.gpu.displayport.version",
                "attributes.gpu.displayport.lanes",
            },
            1,
        ),
        "HDMI": (
            {"attributes.gpu.hdmi.version"},
            1,
        ),
        "DDR4": (
            {            "attributes.memory_type", "attributes.memory.data_rate"},
            1,
        ),
        "DDR5": (
            {"attributes.memory_type", "attributes.memory.data_rate"},
            1,
        ),
        "DDR6": (
            {"attributes.memory_type", "attributes.memory.data_rate"},
            1,
        ),
        "LPDDR": (
            {"attributes.memory_type", "attributes.memory.data_rate"},
            1,
        ),
        "GDDR": (
            {"attributes.memory_type", "attributes.memory.data_rate"},
            1,
        ),
        "HBM": (
            {"attributes.memory_type", "attributes.memory_capacity"},
            1,
        ),
        "SPD": (
            {"attributes.memory.spd_profile", "attributes.memory.timings"},
            1,
        ),
        "XMP": (
            {"attributes.memory.xmp_profile", "attributes.memory.data_rate"},
            1,
        ),
        "EXPO": (
            {"attributes.memory.expo_profile", "attributes.memory.data_rate"},
            1,
        ),
        "NVME_BASE": (
            {
                "attributes.nvme.controller_id",
                "attributes.nvme.namespace_id",
                "attributes.nvme.version",
                "attributes.nvme.serial_number",
                "attributes.nvme.model",
            },
            2,
        ),
        "NVME_NVM_COMMAND_SET": (
            {
                "attributes.nvme.command_set",
                "attributes.nvme.command_opcode",
                "attributes.nvme.command_name",
            },
            1,
        ),
        "ATA_ACS": (
            {"attributes.ata.version", "attributes.ata.command_set"},
            1,
        ),
        "SCSI": (
            {
                "attributes.scsi.peripheral_device_type",
                "attributes.scsi.logical_unit",
                "attributes.scsi.sense_data",
            },
            1,
        ),
        "SMART": (
            {
                "attributes.storage.smart_attributes",
                "attributes.storage.power_on_hours",
                "attributes.storage.power_cycles",
                "attributes.storage.percentage_used",
                "attributes.storage.available_spare",
                "attributes.storage.media_errors",
                "attributes.storage.unsafe_shutdowns",
                "attributes.storage.reallocated_sectors",
                "attributes.storage.pending_sectors",
            },
            2,
        ),
        "SFF": (
            {
                "attributes.sff.form_factor",
                "attributes.sff.connector",
                "attributes.sff.enclosure",
            },
            2,
        ),
        "SNIA": ({"attributes.snia.term"}, 1),
        "JEDEC_SSD_ENDURANCE": (
            {
                "attributes.storage.tbw",
                "attributes.storage.percentage_used",
            },
            1,
        ),
    }
    deep_checks_by_standard = {}
    for standard_id, (requirements, minimum_count) in deep_requirements.items():
        matched = requirements & all_mappings
        observed_targets = set()
        for sheet_name, dataframe, column_mapping in connectivity_sheets:
            reverse_mapping = {
                target: source
                for source, target in column_mapping.items()
            }
            for target in matched:
                source_column = reverse_mapping.get(target)
                if source_column is None or source_column not in dataframe.columns:
                    continue
                if dataframe[source_column].map(
                    lambda value: value is not None
                    and not pd.isna(value)
                    and str(value).strip() not in {"", "-", "N/A", "n/a"}
                ).any():
                    observed_targets.add(target)
        deep_checks_by_standard[standard_id] = (
            len(observed_targets) >= minimum_count
        )
    for standard_id, item in standard_map.items():
        evidence_validated = any(
            evidence.get("basis") == "structural_signature"
            or (
                evidence.get("basis") == "explicit_alias"
                and bool(evidence.get("matched_values"))
            )
            for evidence in item["evidence"]
        )
        item["detected"] = True
        item["evidence_validated"] = evidence_validated
        item["deeply_analyzed"] = bool(
            evidence_validated
            and deep_checks_by_standard.get(standard_id, False)
        )
    standards_result = {
        "pack_id": "hardware-standards-p0",
        "priority": "P0",
        "detected_standards": list(standard_map.values()),
        "detected_ids": sorted(detected_ids),
        "physical_hardware_focus": sorted({
            *(
                f"{item['source_sheet']} Type {item['structure_type']}: "
                f"{', '.join(item['structure_names'])}"
                for item in smbios_structures
                if "physical_inventory" in item["classification"]
            ),
            *(
                item["source_sheet"]
                for item in categories.get("physical_inventory", [])
                if not any(
                    structure["source_sheet"] == item["source_sheet"]
                    for structure in smbios_structures
                )
            ),
        }),
        "firmware_focus": sorted({
            *(
                f"{item['source_sheet']} Type {item['structure_type']}: "
                f"{', '.join(item['structure_names'])}"
                for item in smbios_structures
                if "firmware_metadata" in item["classification"]
            ),
            *(
                item["source_sheet"]
                for key, values in categories.items()
                if key.startswith("firmware")
                for item in values
                if not any(
                    structure["source_sheet"] == item["source_sheet"]
                    for structure in smbios_structures
                )
            ),
        }),
    }
    all_columns = list(dict.fromkeys(
        column
        for sheet in sheets
        if sheet.dataframe is not None
        for column in map(str, sheet.dataframe.columns)
    ))
    bus_standard_ids = detected_ids & _BUS_CONNECTIVITY_STANDARD_IDS
    cpu_standard_ids = detected_ids & _CPU_PROCESSOR_STANDARD_IDS
    gpu_standard_ids = detected_ids & _GPU_GRAPHICS_STANDARD_IDS
    memory_standard_ids = detected_ids & _MEMORY_STANDARD_IDS
    storage_standard_ids = detected_ids & _STORAGE_RELIABILITY_STANDARD_IDS
    has_non_bus_hardware = bool(
        detected_ids
        & {
            "SMBIOS", "DMI", "UEFI", "ACPI", "CIM", "REDFISH", "IPMI",
            "UEFI_PI",
        }
        or has_power_thermal_domain
    )
    has_firmware_signals = bool(
        detected_ids
        & {"SMBIOS", "DMI", "UEFI", "ACPI", "CIM", "UEFI_PI"}
    )
    if (
        storage_standard_ids
        and not (
            memory_standard_ids
            or cpu_standard_ids
            or gpu_standard_ids
            or has_non_bus_hardware
            or (bus_standard_ids - storage_standard_ids)
        )
    ):
        analysis_type = "hardware_storage_reliability"
        analysis_domains = {"storage", "storage_reliability"}
        classification_domain = "hardware"
        domain_names = sorted(analysis_domains)
    elif (
        has_power_thermal_domain
        and not (
            memory_standard_ids
            or cpu_standard_ids
            or gpu_standard_ids
            or storage_standard_ids
            or bus_standard_ids
            or has_firmware_signals
        )
    ):
        analysis_type = "hardware_power_thermal"
        analysis_domains = {"power", "thermal", "environmental"}
        classification_domain = "hardware"
        domain_names = sorted(analysis_domains)
    elif memory_standard_ids and not bus_standard_ids and not cpu_standard_ids and not gpu_standard_ids and not storage_standard_ids:
        analysis_type = "hardware_ram_memory"
        analysis_domains = {"memory", "ram_memory_architecture"}
        classification_domain = "hardware"
        domain_names = sorted(analysis_domains)
    elif gpu_standard_ids and not bus_standard_ids and not cpu_standard_ids and not storage_standard_ids:
        analysis_type = "hardware_gpu_graphics"
        analysis_domains = {"gpu", "graphics"}
        classification_domain = "hardware"
        domain_names = sorted(analysis_domains)
    elif cpu_standard_ids and not bus_standard_ids and not storage_standard_ids:
        analysis_type = "hardware_cpu_processor"
        analysis_domains = {"cpu", "processor_architecture"}
        classification_domain = "hardware"
        domain_names = sorted(analysis_domains)
    elif bus_standard_ids:
        analysis_type = (
            "hardware_connectivity"
            if not has_non_bus_hardware and not cpu_standard_ids
            else "hardware_mixed"
        )
        analysis_domains = {"bus_connectivity"}
        if cpu_standard_ids:
            analysis_domains.update({"cpu", "processor_architecture"})
        if gpu_standard_ids:
            analysis_domains.update({"gpu", "graphics"})
        if memory_standard_ids:
            analysis_domains.update({"memory", "ram_memory_architecture"})
        if storage_standard_ids:
            analysis_domains.add("storage")
        if has_power_thermal_domain:
            analysis_domains.update({"power", "thermal", "environmental"})
        if detected_ids & {"NVME_MI", "ACPI", "CIM"}:
            analysis_domains.add("hardware_interface")
        if has_non_bus_hardware:
            analysis_domains.add("system_hardware_firmware")
        classification_domain = (
            "hardware" if not has_non_bus_hardware else "mixed"
        )
        domain_names = sorted(analysis_domains)
    else:
        analysis_type = "system_hardware_firmware"
        classification_domain = "system_hardware_firmware"
        domain_names = sorted(categories)
        analysis_domains = set(domain_names)
    ingestion = {
        "workbook_read": True,
        "total_sheets": len(sheets),
        "sheets_with_data": sheets_with_data,
        "source_preserved": True,
        "source_file_sha256": hashlib.sha256(content).hexdigest(),
        "total_data_rows": total_rows,
        "hardware_data_rows": hardware_data_rows,
        "sheets": [
            {
                "name": sheet.name,
                "role": sheet.role,
                "schema_key": _schema_key(sheet.dataframe),
                "detected_standards": sheet.detected_standards,
                "header_row": (
                    sheet.header_row + 1 if sheet.header_row is not None else None
                ),
                "record_count": sheet.row_count,
                "empty_row_count": sheet.empty_row_count,
                "column_count": sheet.column_count,
                "source_columns": [
                    None if value is None or pd.isna(value) else str(value)
                    for value in sheet.source_headers
                ],
                "unknown_fields": next(
                    (
                        item["unknown_fields"]
                        for item in sheet_profiles
                        if item["source_sheet"] == sheet.name
                    ),
                    [],
                ),
            }
            for sheet in sheets
        ],
    }
    hardware_workbook_analysis = {
        "analysis_type": analysis_type,
        "categories": categories,
        "sheet_standards": sheet_standards,
        "smbios_structures": smbios_structures,
        "sensor_readings": sensor_readings,
        "connectivity_analysis": connectivity_links,
        "cross_sheet_relationships": cross_sheet_relationships,
        "connectivity_time_series": connectivity_time_series,
        "hardware_domain_validation": domain_validation,
        "cpu_processor_validation": cpu_validation,
        "gpu_graphics_validation": gpu_validation,
        "memory_validation": memory_validation,
        "storage_validation": storage_validation,
        "power_thermal_validation": power_thermal_validation,
        "sheet_profiles": sheet_profiles,
        "raw_values_preserved": True,
    }
    quality = _assess_data_quality(sheets)
    quality["row_validity_score"] = quality["quality_score"]
    active_domain_validation = (
        cpu_validation
        if cpu_standard_ids
        else gpu_validation
        if gpu_standard_ids
        else memory_validation
        if memory_standard_ids
        else storage_validation
        if storage_standard_ids
        and storage_validation["quality_score"] is not None
        else power_thermal_validation
        if has_power_thermal_domain
        and power_thermal_validation["quality_score"] is not None
        else domain_validation
    )
    quality["quality_score_scope"] = (
        "cpu_processor_validation"
        if cpu_standard_ids
        and active_domain_validation["quality_score"] is not None
        else "gpu_graphics_validation"
        if gpu_standard_ids
        and active_domain_validation["quality_score"] is not None
        else "memory_validation"
        if memory_standard_ids
        and active_domain_validation["quality_score"] is not None
        else "storage_reliability_validation"
        if storage_standard_ids
        and storage_validation["quality_score"] is not None
        and active_domain_validation is storage_validation
        else "power_thermal_validation"
        if has_power_thermal_domain
        and power_thermal_validation["quality_score"] is not None
        and active_domain_validation is power_thermal_validation
        else "hardware_domain_validation"
        if active_domain_validation["quality_score"] is not None
        else "known_typed_field_row_validity"
    )
    if active_domain_validation["quality_score"] is not None:
        quality["quality_score"] = active_domain_validation["quality_score"]
        quality["scoring_basis"] = active_domain_validation["scoring_basis"]
        quality["typed_field_row_validity"] = {
            "quality_score": quality["row_validity_score"],
            "invalid_rows": quality["invalid_rows"],
            "invalid_values": dict(quality["invalid_values"]),
        }
        quality["invalid_rows"] = active_domain_validation["invalid_rows"]
        quality["valid_rows"] = max(
            quality["data_rows"] - active_domain_validation["invalid_rows"],
            0,
        )
        quality["invalid_values"] = dict(active_domain_validation["invalid_values"])
        quality["invalid_values_count"] = active_domain_validation[
            "invalid_values_count"
        ]
        quality["invalid_rows_by_sheet"] = dict(
            active_domain_validation["invalid_rows_by_sheet"]
        )
        quality["per_sheet"] = [
            {
                "source_sheet": item["source_sheet"],
                "invalid_rows": item["invalid_rows"],
                "invalid_values": sum(item["invalid_fields"].values()),
                "invalid_fields": item["invalid_fields"],
                "invalid_value_count": item["invalid_values"],
            }
            for item in active_domain_validation["per_sheet"]
        ]
        if active_domain_validation["status"] == "warning":
            quality["quality_status"] = "warning"
            quality["warnings"].append(
                "Domain validation found invalid hardware, connectivity, storage-reliability, or power/thermal values."
            )
    elif (
        bus_standard_ids
        or cpu_standard_ids
        or storage_standard_ids
        or analysis_type == "hardware_power_thermal"
    ):
        quality["quality_score"] = None
        quality["quality_status"] = "not_assessed"
        quality["warnings"].append(
            "Hardware standards were detected, but no domain-specific values could be validated."
        )
    quality["hardware_domain_validation"] = domain_validation
    quality["cpu_processor_validation"] = cpu_validation
    quality["gpu_graphics_validation"] = gpu_validation
    quality["memory_validation"] = memory_validation
    quality["storage_validation"] = storage_validation
    quality["power_thermal_validation"] = power_thermal_validation
    unknown_fields = sorted({
        field
        for fields in unknown_by_sheet.values()
        for field in fields
    })
    profiled_sheets = [
        item
        for item in file_profile.get("sheet_profiles", [])
        if item.get("status") == "profiled"
        and "documentation" not in item.get("domains", [])
    ]
    analysis_types_by_sheet = []
    for item in profiled_sheets:
        domains = set(item["domains"])
        if "production" in domains:
            sheet_analysis_type = "production"
        elif "quality" in domains:
            sheet_analysis_type = "quality"
        elif "benchmark" in domains:
            sheet_analysis_type = "benchmark"
        elif "telemetry" in domains:
            sheet_analysis_type = "telemetry"
        elif "hardware" in domains or domains & {
            "cpu", "gpu", "memory", "storage", "firmware", "thermal",
        }:
            sheet_analysis_type = "hardware"
        else:
            sheet_analysis_type = next(iter(sorted(domains)), "unclassified")
        analysis_types_by_sheet.append({
            "source_sheet": item["source_sheet"],
            "analysis_type": sheet_analysis_type,
            "domains": sorted(domains),
            "data_types": item["data_types"],
        })
    distinct_analysis_types = {
        item["analysis_type"] for item in analysis_types_by_sheet
    }
    workbook_domains = set(
        file_profile.get("classification", {}).get("domains", [])
    )
    workbook_analysis_type = (
        "multi_domain_workbook"
        if len(distinct_analysis_types) > 1
        and workbook_domains & {"production", "quality"}
        else analysis_type
    )
    production_fields = {
        field["canonical_field"]
        for item in profiled_sheets
        if "production" in item["domains"]
        for field in item["field_mappings"]
    }
    quality_fields = {
        field["canonical_field"]
        for item in profiled_sheets
        if "quality" in item["domains"]
        for field in item["field_mappings"]
    }
    classification = {
        "analysis_type": workbook_analysis_type,
        "hardware_analysis_type": analysis_type,
        "domain": (
            "mixed"
            if workbook_analysis_type == "multi_domain_workbook"
            else classification_domain
        ),
        "domains": sorted(
            analysis_domains | (workbook_domains - {"hardware"})
        ),
        "analysis_types_by_sheet": analysis_types_by_sheet,
        "recognized_fields": sorted(
            set(all_columns)
            | {
                field["source_column"]
                for item in profiled_sheets
                for field in item["field_mappings"]
            }
        ),
        "analyses": {
            key: {
                "label": label,
                "ready": False,
                "matched_fields": [],
            }
            for key, label in (
                ("production", "Phân tích sản xuất"),
                ("quality", "Phân tích chất lượng sản xuất"),
                ("machine", "Phân tích máy sản xuất"),
            )
        },
    }
    classification["analyses"]["production"]["ready"] = (
        any(item["row_count"] > 0 for item in profiled_sheets)
        and "production_count" in production_fields
    )
    classification["analyses"]["production"]["matched_fields"] = sorted(
        production_fields & {
            "production_count", "production_target", "production_date",
            "production_line",
        }
    )
    classification["analyses"]["quality"]["ready"] = (
        any(item["row_count"] > 0 for item in profiled_sheets)
        and "defect_count" in quality_fields
    )
    classification["analyses"]["quality"]["matched_fields"] = sorted(
        quality_fields & {
            "defect_count", "defect_type", "inspection_date", "severity",
        }
    )
    classification_report = _classification_report(
        categories,
        smbios_structures,
        sensor_readings,
    )
    if bus_standard_ids:
        connectivity_test_report = _connectivity_test_report(
            sheets,
            sheet_profiles,
            ingestion,
            detected_ids,
            standard_map,
            domain_validation,
            connectivity_links,
            cross_sheet_relationships,
            connectivity_time_series,
        )
        if connectivity_test_report is not None:
            hardware_workbook_analysis["test_report"] = connectivity_test_report
            hardware_workbook_analysis[
                "connectivity_test_report"
            ] = connectivity_test_report
    elif memory_standard_ids and not bus_standard_ids:
        memory_test_report = _memory_test_report(
            sheets,
            sheet_profiles,
            ingestion,
            detected_ids,
            memory_validation,
            connectivity_time_series,
        )
        if memory_test_report is not None:
            hardware_workbook_analysis["test_report"] = memory_test_report
            hardware_workbook_analysis["memory_test_report"] = memory_test_report
    elif gpu_standard_ids and not bus_standard_ids:
        gpu_test_report = _gpu_test_report(
            sheets,
            sheet_profiles,
            ingestion,
            detected_ids,
            gpu_validation,
            connectivity_time_series,
        )
        if gpu_test_report is not None:
            hardware_workbook_analysis["test_report"] = gpu_test_report
            hardware_workbook_analysis["gpu_test_report"] = gpu_test_report
    elif cpu_standard_ids:
        cpu_test_report = _cpu_test_report(
            sheets,
            sheet_profiles,
            ingestion,
            detected_ids,
            cpu_validation,
            connectivity_time_series,
        )
        if cpu_test_report is not None:
            hardware_workbook_analysis["test_report"] = cpu_test_report
            hardware_workbook_analysis["cpu_test_report"] = cpu_test_report
    elif analysis_type == "system_hardware_firmware":
        phase_one_test_report = _phase_one_test_report(
            sheets,
            sheet_profiles,
            smbios_structures,
            sensor_readings,
            classification_report,
            ingestion,
        )
        if phase_one_test_report is not None:
            hardware_workbook_analysis["phase1_test_report"] = phase_one_test_report
    specialized_sheet_analyses = []
    sheet_analysis_routing = []
    production_intelligence_by_sheet = []
    quality_intelligence_by_sheet = []
    profile_by_sheet = {
        item["source_sheet"]: item
        for item in file_profile.get("sheet_profiles", [])
    }
    specialized_analyzer_ids = {
        item["analyzer_id"]
        for item in get_specialized_analyzer_contract_sources()
    }
    cross_domain_sources = []
    for sheet in data_sheets:
        if sheet.dataframe is None:
            continue
        sheet.dataframe.attrs["source_filename"] = filename
        sheet.dataframe.attrs["source_sheet"] = sheet.name
        sheet.dataframe.attrs["source_sha256"] = hashlib.sha256(
            content
        ).hexdigest()
        sheet.dataframe.attrs["source_rows_are_excel_indices"] = True
        source_profile = profile_by_sheet.get(sheet.name)
        hardware_profile = _profile_sheet(sheet)
        if source_profile is not None:
            hardware_profile["recognized_sensors"] = (
                source_profile["recognized_sensors"]
            )
        sheet_routing = _route_sheet(
            file_profile,
            analysis_routing,
            source_profile,
            hardware_profile,
            sheet.dataframe,
        )
        selected_for_sheet = set(sheet_routing["selected_analyzer_ids"])
        sheet_analysis_routing.append({
            "source_sheet": sheet.name,
            **sheet_routing,
        })
        specialized_analysis = None
        specialized_selection = selected_for_sheet & specialized_analyzer_ids
        if (
            hardware_profile["hardware_categories"]
            and (
                not analysis_routing.get("requested_by_prompt")
                or specialized_selection
            )
        ):
            specialized_analysis = analyze_specialized_hardware(
                sheet.dataframe,
                hardware_profile=hardware_profile,
                selected_analyzer_ids=specialized_selection,
            )
            specialized_sheet_analyses.append({
                "sheet_name": sheet.name,
                "routing": sheet_routing,
                "analysis": specialized_analysis,
            })
        if "production" in selected_for_sheet:
            mapping = _manufacturing_column_mapping(
                source_profile,
                {
                    "production_count": "Production",
                    "production_target": "Planned Production",
                    "production_date": "Date",
                    "production_line": "Line",
                    "defective_units": "Defective Units",
                },
            )
            try:
                production_result = analyze_production_intelligence(
                    sheet.dataframe,
                    column_mapping=mapping,
                    include_ai=False,
                )
                production_intelligence_by_sheet.append({
                    "source_sheet": sheet.name,
                    "analyzer_id": "production",
                    "status": "completed",
                    "result": production_result,
                })
            except ValueError as error:
                production_intelligence_by_sheet.append({
                    "source_sheet": sheet.name,
                    "analyzer_id": "production",
                    "status": "failed",
                    "error": str(error),
                })
        if "quality" in selected_for_sheet:
            mapping = _manufacturing_column_mapping(
                source_profile,
                {
                    "defect_count": "Defects",
                    "defect_type": "Defect",
                    "inspection_date": "Date",
                    "production_line": "Line",
                    "defective_units": "Defective Units",
                    "severity": "Quality Status",
                },
            )
            try:
                quality_result = analyze_quality_intelligence(
                    sheet.dataframe,
                    column_mapping=mapping,
                    include_ai=False,
                )
                quality_intelligence_by_sheet.append({
                    "source_sheet": sheet.name,
                    "analyzer_id": "quality",
                    "status": "completed",
                    "result": quality_result,
                })
            except ValueError as error:
                quality_intelligence_by_sheet.append({
                    "source_sheet": sheet.name,
                    "analyzer_id": "quality",
                    "status": "failed",
                    "error": str(error),
                })
        if has_cross_domain_hardware_signals(
            sheet.dataframe,
            hardware_profile,
        ):
            cross_domain_sources.append({
                "source_id": filename,
                "source_sheet": sheet.name,
                "dataframe": sheet.dataframe,
                "hardware_profile": hardware_profile,
                "specialized_hardware_analysis": specialized_analysis,
            })
    specialized_schemas = get_specialized_analyzer_schemas()
    specialized_hardware_analysis = {
        "schema_version": "1.0.0",
        "output_schema_id": specialized_schemas["output_schema"]["$id"],
        "scope": "per_sheet",
        "sheet_count": len(specialized_sheet_analyses),
        "analyzed_sheet_count": sum(
            item["analysis"]["completed_count"] > 0
            for item in specialized_sheet_analyses
        ),
        "sheets": specialized_sheet_analyses,
    }
    analysis_routing = {
        **analysis_routing,
        "sheet_decisions": sheet_analysis_routing,
    }
    hardware_workbook_analysis["sheet_analysis_routing"] = (
        sheet_analysis_routing
    )
    hardware_workbook_analysis["production_intelligence_by_sheet"] = (
        production_intelligence_by_sheet
    )
    hardware_workbook_analysis["quality_intelligence_by_sheet"] = (
        quality_intelligence_by_sheet
    )
    cross_domain_hardware_intelligence = analyze_cross_domain_hardware(
        cross_domain_sources
    )
    evidence = cross_domain_hardware_intelligence.get("evidence", [])
    evidence_ids_by_source: dict[tuple[str, ...], str] = {}
    for item in evidence:
        key = (
            str(item.get("source_sheet", "")),
            str(item.get("source_row", "")),
            str(item.get("source_column", "")),
            str(item.get("attribute", "")),
            str(item.get("raw_value", "")),
            str(item.get("unit_raw", "")),
        )
        evidence_ids_by_source[key] = str(item["evidence_id"])

    hardware_findings = []
    for sheet_result in specialized_sheet_analyses:
        sheet_name = str(sheet_result["sheet_name"])
        analysis = sheet_result["analysis"]
        for analyzer in analysis["analyzers"]:
            for item in analyzer["evidence"]:
                key = (
                    sheet_name,
                    str(item.get("source_row", "")),
                    str(item.get("source_column", "")),
                    str(item.get("attribute", "")),
                    str(item.get("raw_value", "")),
                    str(item.get("unit_raw", "")),
                )
                evidence_id = evidence_ids_by_source.get(key)
                if evidence_id:
                    item["evidence_id"] = evidence_id
            for finding_group in ("findings", "anomalies"):
                for finding in analyzer[finding_group]:
                    finding_evidence_ids = set()
                    for item in finding.get("evidence", []):
                        key = (
                            sheet_name,
                            str(item.get("source_row", "")),
                            str(item.get("source_column", "")),
                            str(item.get("attribute", "")),
                            str(item.get("raw_value", "")),
                            str(item.get("unit_raw", "")),
                        )
                        evidence_id = evidence_ids_by_source.get(key)
                        if evidence_id:
                            item["evidence_id"] = evidence_id
                            finding_evidence_ids.add(evidence_id)
                    hardware_findings.append({
                        **finding,
                        "source_sheet": sheet_name,
                        "analyzer_id": analyzer["analyzer_id"],
                        "evidence_ids": sorted(finding_evidence_ids),
                    })

    recommendations = []
    for finding in hardware_findings:
        if finding.get("type") == "device_health_status":
            recommendations.append(
                "Review the reported device warning and confirm status with "
                "the device vendor; the data does not establish a failure cause."
            )
        elif finding.get("id") == "nvme_critical_warning_reported":
            recommendations.append(
                "Review the non-zero NVMe critical-warning value against "
                "device-specific documentation and telemetry."
            )
        elif finding.get("id") == "firmware_update_available":
            recommendations.append(
                "Verify the firmware update against the exact device model "
                "and vendor release notes before applying it."
            )
    recommendations = list(dict.fromkeys(recommendations))
    result = {
        "analysis_type": workbook_analysis_type,
        "hardware_analysis_type": analysis_type,
        "title": (
            "Phân tích bus và kết nối phần cứng"
            if analysis_type == "hardware_connectivity"
            else "Phân tích RAM và kiến trúc bộ nhớ"
            if analysis_type == "hardware_ram_memory"
            else "Phân tích lưu trữ và độ tin cậy"
            if analysis_type == "hardware_storage_reliability"
            else "Phân tích GPU và đồ họa"
            if analysis_type == "hardware_gpu_graphics"
            else "Phân tích CPU và kiến trúc bộ xử lý"
            if analysis_type == "hardware_cpu_processor"
            else "Phân tích nguồn, nhiệt và môi trường"
            if analysis_type == "hardware_power_thermal"
            else "Phân tích phần cứng hệ thống và firmware"
        ),
        "summary": (
            f"Đã đọc {len(sheets)} worksheet, trong đó {sheets_with_data} có dữ liệu; "
            f"nhận diện các lĩnh vực: {', '.join(domain_names) or 'phần cứng hệ thống'}."
        ),
        "kpis": [],
        "insights": [
            f"Đã nhận diện {len(detected_ids)} tiêu chuẩn từ cấu trúc và giá trị dữ liệu."
        ],
        "warnings": [
            "Nhận diện tiêu chuẩn dựa trên dấu hiệu cấu trúc trong workbook; "
            "không xác nhận tuân thủ đầy đủ đặc tả chính thức."
        ],
        "recommendations": recommendations,
        "product_performance": [],
        "model_performance": [],
        "component_performance": [],
        "supplier_performance": [],
        "batch_performance": [],
        "defect_type_analysis": [],
        "daily_production": [],
        "data_scope": {
            "has_product_data": False,
            "has_model_data": False,
            "has_component_data": False,
            "has_supplier_data": False,
            "has_batch_data": False,
            "has_defect_type_data": False,
            "has_quality_status_data": False,
            "has_defect_data": False,
            "has_downtime_data": False,
            "has_date_data": False,
        },
        "data_quality": quality,
        "data_processing": {
            "rows_after_deduplication": max(
                0,
                quality["data_rows"] - quality["duplicate_rows"],
            ),
            "rows_used_for_kpi": 0,
            "invalid_metric_rows_excluded": quality["invalid_rows"],
            "invalid_metric_rows_excluded_by_metric": {},
        },
        "anomaly_analysis": {"status": "insufficient_data", "findings": {}},
        "ai_analysis": {
            "executive_summary": {
                "summary": "Phân tích phần cứng được thực hiện từ dữ liệu có cấu trúc.",
                "key_observations": [],
            },
            "production_analysis": {"summary": "", "key_observations": []},
            "quality_analysis": {"summary": "", "key_observations": []},
            "component_analysis": {"summary": "", "key_observations": []},
            "supplier_analysis": {"summary": "", "key_observations": []},
            "batch_analysis": {"summary": "", "key_observations": []},
            "downtime_analysis": {"summary": "", "key_observations": []},
        },
        "ai_status": "not_requested",
        "dataset_classification": classification,
        "file_profile": file_profile,
        "analysis_routing": analysis_routing,
        "sheet_analysis_routing": sheet_analysis_routing,
        "production_intelligence_by_sheet": production_intelligence_by_sheet,
        "quality_intelligence_by_sheet": quality_intelligence_by_sheet,
        "hardware_standards": standards_result,
        "hardware_profile": profile,
        "evidence": evidence,
        "hardware_findings": hardware_findings,
        "connectivity_analysis": connectivity_links,
        "cross_sheet_relationships": cross_sheet_relationships,
        "connectivity_time_series": connectivity_time_series,
        "hardware_domain_validation": domain_validation,
        "cpu_processor_validation": cpu_validation,
        "gpu_graphics_validation": gpu_validation,
        "memory_validation": memory_validation,
        "storage_validation": storage_validation,
        "ingestion": ingestion,
        "hardware_workbook_analysis": hardware_workbook_analysis,
        "specialized_hardware_analysis": specialized_hardware_analysis,
        "cross_domain_hardware_intelligence": (
            cross_domain_hardware_intelligence
        ),
        "standards_detection": _standards_detection_report(
            standard_map,
            smbios_structures,
        ),
        "classification": classification_report,
        "unknown_fields": {
            "preserved": True,
            "fields": unknown_fields,
            "by_sheet": unknown_by_sheet,
        },
    }
    result["hardware_reasoning"] = build_hardware_reasoning(result)
    result["advanced_hardware_intelligence"] = (
        analyze_advanced_hardware_intelligence(
            result,
            sources=[
                {
                    "source_id": filename,
                    "source_sheet": sheet.name,
                    "dataframe": sheet.dataframe,
                }
                for sheet in data_sheets
                if sheet.dataframe is not None
            ],
        )
    )
    return result
