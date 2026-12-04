from __future__ import annotations

import json
from typing import Any

from app.services.analysis_execution.execution_context import ExecutionContext
from app.services.analysis_execution.execution_graph import ExecutionGraph


def create_analysis_execution_result(
    graph: ExecutionGraph,
    *,
    source_fingerprint: str,
    analyzer_ids: list[str],
    result_data: dict[str, Any],
) -> dict[str, Any]:
    stage_status = {
        node.node_id: "completed"
        for node in graph.nodes
    }
    specialized = result_data.get("specialized_hardware_analysis") or {}
    nested_analyses = [
        specialized,
        *[
            sheet.get("analysis") or {}
            for sheet in specialized.get("sheets", [])
        ],
    ]
    analyzer_versions: dict[str, str] = {}
    rule_versions: dict[str, str] = {}
    analyzer_statuses: dict[str, list[str]] = {}
    analyzer_details: dict[str, list[dict[str, Any]]] = {}
    for analysis in nested_analyses:
        analyzer_versions.update(analysis.get("analyzer_versions", {}))
        rule_versions.update(analysis.get("analyzer_rule_versions", {}))
        for node in (analysis.get("execution") or {}).get("nodes", []):
            analyzer_statuses.setdefault(node["node_id"], []).append(
                node["status"]
            )
            analyzer_details.setdefault(node["node_id"], []).append(node)

    routing = result_data.get("analysis_routing") or {}
    version_signature = json.dumps(
        {
            "plan": "1.0.0",
            "routing_rule_version": routing.get("routing_rule_version"),
            "registry_version": routing.get("registry_version"),
            "analyzer_versions": analyzer_versions,
            "rule_versions": rule_versions,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    context = ExecutionContext.create(
        source_fingerprint=source_fingerprint,
        plan_version=version_signature,
        analyzer_ids=analyzer_ids,
    )

    node_details: dict[str, dict[str, Any]] = {}
    for node in graph.nodes:
        if node.node_id.startswith("analyzer:"):
            analyzer_id = node.node_id.removeprefix("analyzer:")
            matching_statuses = analyzer_statuses.get(analyzer_id, [])
            stage_status[node.node_id] = (
                "completed"
                if "completed" in matching_statuses
                else "failed"
                if "failed" in matching_statuses
                else "not_applicable"
            )
            matching_details = analyzer_details.get(analyzer_id, [])
            node_details[node.node_id] = {
                "attempt_count": max(
                    (item.get("attempt_count", 0) for item in matching_details),
                    default=0,
                ),
                "errors": [
                    item["error"]
                    for item in matching_details
                    if item.get("error")
                ],
            }
        elif node.node_id == "cross_domain":
            stage_status[node.node_id] = (
                "completed"
                if result_data.get("cross_domain_hardware_intelligence")
                else "not_applicable"
            )
        elif node.node_id == "evidence_aggregation":
            stage_status[node.node_id] = (
                "completed"
                if "evidence" in result_data or specialized
                else "insufficient_data"
            )

    return {
        "execution_id": context.execution_id,
        "correlation_id": context.correlation_id,
        "idempotency_key": context.idempotency_key,
        "plan_version": "1.0.0",
        "routing_rule_version": routing.get("routing_rule_version"),
        "registry_version": routing.get("registry_version"),
        "status": (
            "failed"
            if "failed" in stage_status.values()
            else "completed_with_warnings"
            if any(
                status in {"blocked", "insufficient_data"}
                for status in stage_status.values()
            )
            else "completed"
        ),
        "nodes": [
            {
                **node,
                "status": stage_status[node["node_id"]],
                **node_details.get(node["node_id"], {}),
            }
            for node in graph.as_dicts()
        ],
    }
