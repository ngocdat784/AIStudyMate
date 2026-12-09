from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _items(value: Any) -> list[Any]:
    if isinstance(value, dict):
        value = value.get("items", [])
    return value if isinstance(value, list) else []


def _pick(value: Any, keys: tuple[str, ...]) -> dict[str, Any]:
    mapping = _as_dict(value)
    return {key: mapping[key] for key in keys if key in mapping}


def _status(value: Any) -> Any:
    return _as_dict(value).get("status")


def build_summary_report(response: Any) -> dict[str, Any]:
    data = _as_dict(response)
    routing = _as_dict(data.get("analysis_routing"))
    execution = _as_dict(data.get("analysis_execution"))
    profile = _as_dict(data.get("hardware_profile"))
    quality = _as_dict(profile.get("data_quality"))
    classification = _as_dict(data.get("dataset_classification"))
    trace = _as_dict(data.get("evidence_traceability"))

    decisions = []
    for decision in _items(routing.get("decisions")):
        if not isinstance(decision, dict):
            continue
        decisions.append({
            "analyzer": decision.get("analyzer_id"),
            "status": decision.get("status"),
            "reason": decision.get("reason"),
            "matched": _items(decision.get("matched_fields")),
            "missing": _items(decision.get("missing_fields")),
            "missing_units": _items(decision.get("missing_units")),
        })

    nodes = []
    for node in _items(execution.get("nodes")):
        if not isinstance(node, dict):
            continue
        nodes.append({
            "node": node.get("node_id", node.get("id", node.get("name"))),
            "status": node.get("status"),
            "errors": _items(node.get("errors")),
        })

    sensors = [
        _pick(
            sensor,
            ("sensor_raw", "sensor_id", "unit", "category"),
        )
        for sensor in _items(profile.get("recognized_sensors"))
        if isinstance(sensor, dict)
    ]

    quality_result = {
        "status": quality.get("status"),
        "row_count": quality.get("row_count"),
        "completeness": _status(quality.get("completeness")),
        "validity": _status(quality.get("validity")),
        "consistency": _status(quality.get("consistency")),
        "uniqueness": _status(quality.get("uniqueness")),
        "temporal_integrity": _status(quality.get("temporal_integrity")),
    }

    domain_analyses = _as_dict(data.get("domain_analyses"))
    domains = {
        name: {"summary": result.get("summary")}
        for name, result in domain_analyses.items()
        if isinstance(result, dict)
    }

    trace_fields = (
        "status",
        "reference_count",
        "total_evidence_count",
        "validated_evidence_count",
        "unresolved_evidence_count",
    )
    trace_result = _pick(trace, trace_fields)
    if "total_evidence_count" not in trace_result and "reference_count" in trace:
        trace_result["total_evidence_count"] = trace["reference_count"]

    return {
        "analysis_type": data.get("analysis_type"),
        "title": data.get("title"),
        "summary": data.get("summary"),
        "ai_status": data.get("ai_status"),
        "analysis_history_id": data.get("analysis_history_id"),
        "dataset_domains": _items(classification.get("hardware_domains")),
        "sensors": sensors,
        "data_quality": quality_result,
        "domains": domains,
        "routing": {
            "status": routing.get("status"),
            "selected": _items(routing.get("selected_analyzer_ids")),
            "decisions": decisions,
        },
        "execution": nodes,
        "warnings": _items(data.get("warnings")),
        "evidence_traceability": trace_result,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Create a concise report from a saved HardwareAI response JSON."
    )
    parser.add_argument(
        "input",
        nargs="?",
        type=Path,
        default=Path("analysis_result.json"),
        help="Input response JSON (default: analysis_result.json).",
    )
    parser.add_argument(
        "--output",
        "-o",
        type=Path,
        default=Path("analysis_compact.json"),
        help="Output report JSON (default: analysis_compact.json).",
    )
    arguments = parser.parse_args(argv)

    try:
        response = json.loads(arguments.input.read_text(encoding="utf-8"))
    except OSError as error:
        print(f"Cannot read input JSON: {error}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as error:
        print(
            f"Invalid JSON at line {error.lineno}, column {error.colno}: "
            f"{error.msg}",
            file=sys.stderr,
        )
        return 2

    report = build_summary_report(response)
    serialized = json.dumps(
        report,
        ensure_ascii=False,
        indent=2,
        allow_nan=False,
    )
    try:
        arguments.output.parent.mkdir(parents=True, exist_ok=True)
        arguments.output.write_text(serialized + "\n", encoding="utf-8")
    except OSError as error:
        print(f"Cannot write report JSON: {error}", file=sys.stderr)
        return 2

    try:
        print(serialized)
    except UnicodeEncodeError:
        print(json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False))
    print(f"\nSaved: {arguments.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
