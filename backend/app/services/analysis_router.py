from __future__ import annotations

import re
import unicodedata
from typing import Any

from app.services.analysis_capabilities.analyzer_validator import assess_analyzer
from app.services.analysis_capabilities.registry_loader import load_default_registry


_INTENT_TERMS = {
    "cpu": ("cpu", "processor", "bộ xử lý", "vi xử lý", "xeon", "ryzen"),
    "gpu": ("gpu", "graphics", "đồ họa", "card màn hình", "vram"),
    "memory": ("memory", "ram", "bộ nhớ"),
    "storage": ("storage", "ssd", "hdd", "nvme", "ổ cứng", "lưu trữ"),
    "firmware": ("bios", "smbios", "uefi", "firmware"),
    "connectivity": ("pcie", "pci express", "connectivity", "kết nối", "bus"),
    "power": ("power", "voltage", "watt", "công suất", "điện áp"),
    "thermal": ("thermal", "temperature", "temp", "nhiệt độ", "quạt", "fan"),
    "diagnostic": ("diagnostic", "health", "status", "lỗi", "sức khỏe", "chẩn đoán"),
    "performance": ("benchmark", "performance", "fps", "throughput", "latency", "hiệu năng"),
    "production": ("production", "manufacturing", "sản xuất", "sản lượng"),
    "quality": ("quality", "inspection", "defect", "chất lượng", "kiểm tra", "lỗi sản phẩm"),
}
_RULE_VERSION = "1.0.0"


def _normalize_prompt(prompt: str) -> str:
    decomposed = unicodedata.normalize("NFKD", prompt.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def requested_analyzers(prompt: str | None) -> set[str]:
    if not prompt or not prompt.strip():
        return set()
    normalized = _normalize_prompt(prompt)
    requested: set[str] = set()
    for analyzer_id, terms in _INTENT_TERMS.items():
        for term in terms:
            normalized_term = _normalize_prompt(term)
            term_pattern = rf"(?<!\w){re.escape(normalized_term)}(?!\w)"
            if not re.search(term_pattern, normalized):
                continue
            negated_pattern = (
                rf"\b(?:khong|don't|do not|exclude|except|tru)\b"
                rf"[^,;.!?\n]{{0,40}}{term_pattern}"
            )
            if not re.search(negated_pattern, normalized):
                requested.add(analyzer_id)
                break
    return requested


def _decision_explanation(decision: dict[str, Any]) -> str:
    if decision["status"] == "selected":
        matched = ", ".join(decision.get("matched_fields", []))
        return (
            f"Được chọn vì dữ liệu khớp các trường: {matched}."
            if matched
            else "Được chọn vì dữ liệu đáp ứng các điều kiện của analyzer."
        )
    if decision["reason"] == "not_requested_by_custom_prompt":
        return "Không chọn vì yêu cầu phân tích hiện tại không đề cập analyzer này."
    missing = decision.get("missing_fields", [])
    missing_units = decision.get("missing_units", [])
    if missing or missing_units:
        details = []
        if missing:
            details.append(f"thiếu trường {', '.join(missing)}")
        if missing_units:
            details.append(f"thiếu đơn vị {', '.join(missing_units)}")
        return f"Chưa đủ dữ liệu: {'; '.join(details)}."
    if decision["reason"] == "no_supported_fields_present":
        return "Không chọn vì chưa nhận diện trường dữ liệu được analyzer hỗ trợ."
    return "Không chọn vì dữ liệu hiện có chưa phù hợp với analyzer."


def route_analysis(
    profile: dict[str, Any],
    *,
    custom_prompt: str | None = None,
) -> dict[str, Any]:
    registry = load_default_registry()
    requested = requested_analyzers(custom_prompt)
    decisions: list[dict[str, Any]] = []
    for contract in registry.list_contracts():
        explicitly_requested = contract.analyzer_id in requested
        decision = assess_analyzer(
            contract,
            profile,
            explicitly_requested=explicitly_requested,
        )
        if not requested and decision["status"] == "selected":
            decision["reason"] = "profile_requirements_satisfied"
        elif requested and not explicitly_requested:
            decision["status"] = "not_applicable"
            decision["reason"] = "not_requested_by_custom_prompt"
        decision["explanation"] = _decision_explanation(decision)
        decisions.append(decision)
    return {
        "status": (
            "selected"
            if any(item["status"] == "selected" for item in decisions)
            else "insufficient_data"
            if any(item["status"] == "insufficient_data" for item in decisions)
            else "not_applicable"
        ),
        "routing_rule_version": _RULE_VERSION,
        "registry_version": "1.0.0",
        "prompt_intents": sorted(requested),
        "requested_by_prompt": bool(requested),
        "selected_analyzer_ids": [
            item["analyzer_id"]
            for item in decisions
            if item["status"] == "selected"
        ],
        "decisions": decisions,
        "deterministic": True,
        "ai_used_for_routing": False,
    }
