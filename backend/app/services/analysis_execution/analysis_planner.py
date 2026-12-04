from __future__ import annotations

from typing import Any
from uuid import uuid4

from app.services.analysis_execution.execution_graph import (
    ExecutionGraph,
    ExecutionNode,
)


PLANNING_VERSION = "1.0.0"


def build_analysis_graph(routing: dict[str, Any]) -> ExecutionGraph:
    selected_ids = sorted(set(routing.get("selected_analyzer_ids", [])))
    nodes = [
        ExecutionNode("file_profiling", "profiling"),
        ExecutionNode("semantic_mapping", "semantic_mapping", ("file_profiling",)),
        ExecutionNode("analysis_routing", "routing", ("semantic_mapping",)),
    ]
    analyzer_node_ids = []
    for analyzer_id in selected_ids:
        node_id = f"analyzer:{analyzer_id}"
        analyzer_node_ids.append(node_id)
        nodes.append(
            ExecutionNode(
                node_id,
                "analyzer",
                ("analysis_routing",),
                analyzer_id,
            )
        )
    upstream = tuple(analyzer_node_ids) or ("analysis_routing",)
    nodes.extend([
        ExecutionNode("cross_domain", "cross_domain", upstream),
        ExecutionNode("evidence_aggregation", "evidence", ("cross_domain",)),
        ExecutionNode("final_result", "result", ("evidence_aggregation",)),
    ])
    return ExecutionGraph(tuple(nodes))


def create_analysis_plan(
    profile: dict[str, Any],
    routing: dict[str, Any],
) -> dict[str, Any]:
    graph = build_analysis_graph(routing)
    return {
        "plan_id": f"PLAN-{uuid4().hex}",
        "plan_version": PLANNING_VERSION,
        "profile_id": profile.get("profile_id"),
        "routing_rule_version": routing.get("routing_rule_version"),
        "registry_version": routing.get("registry_version"),
        "status": "planned",
        "deterministic": True,
        "execution_order": graph.topological_order(),
        "nodes": graph.as_dicts(),
    }
