from __future__ import annotations

import re
from typing import Any


_TABLE_DOMAIN_PATTERNS = {
    "cpu": r"\b(cpu|processor|core|thread)\b",
    "gpu": r"\b(gpu|graphics|vulkan|cuda|rocm|nvidia|radeon)\b",
    "memory": r"\b(memory|ram|dram|ddr[0-9]?|lpddr|gddr|hbm)\b",
    "storage": r"\b(storage|nvme|ssd|hdd|smart|sas|sata|scsi)\b",
    "connectivity": r"\b(pcie|pci express|usb|thunderbolt|sdio|ethernet)\b",
    "power_thermal": r"\b(fan|pump|temperature|thermal|watt|rpm|voltage)\b",
    "production": r"\b(production|quantity|output|defects|downtime)\b",
}


def detect_domains(
    parsed: dict[str, Any],
    hardware_profile: dict[str, Any],
) -> list[str]:
    domains = set(str(item) for item in parsed.get("detected_domains", []))
    if hardware_profile.get("hardware_categories"):
        domains.add("hardware")
    if any(
        str(item.get("canonical_field", "")).startswith(
            ("production", "quality", "supplier")
        )
        for item in hardware_profile.get("column_semantics", [])
    ):
        domains.add("manufacturing")
    return sorted(domains)


def detect_table_domains(
    table: dict[str, Any],
    hardware_profile: dict[str, Any],
) -> list[str]:
    domains: set[str] = set()
    headers = [
        str(column.get("name", ""))
        for column in table.get("columns", [])
    ]
    for domain, pattern in _TABLE_DOMAIN_PATTERNS.items():
        if any(re.search(pattern, header, re.IGNORECASE) for header in headers):
            domains.add(domain)
    if hardware_profile.get("hardware_categories"):
        domains.add("hardware")
    if any(item in {"production", "quality"} for item in domains):
        domains.add("manufacturing")
    return sorted(domains)
