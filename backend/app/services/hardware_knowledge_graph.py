from __future__ import annotations

from collections import Counter
from typing import Any

from app.services.hardware_knowledge_base import load_knowledge_json
from app.services.telemetry_interoperability import (
    validate_instance_against_schema,
)

HARDWARE_KNOWLEDGE_GRAPH_VERSION = "1.0.0"
_ENTITY_TYPES = {
    "cpu_processor": "cpu",
    "gpu_graphics": "gpu",
    "memory": "ram",
    "storage": "storage",
    "firmware": "firmware",
    "connectivity": "bus",
    "power_thermal": "sensor",
}
_OUTPUT_SCHEMA = load_knowledge_json(
    "schemas/hardware_knowledge_graph_schema.json"
)


def build_hardware_knowledge_graph(
    sources: list[dict[str, Any]],
    *,
    compatibility_checks: list[dict[str, Any]] | None = None,
    source_evidence: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    nodes: dict[str, dict[str, Any]] = {}
    edges: dict[tuple[str, str, str, str], dict[str, Any]] = {}

    def add_node(
        node_id: str,
        entity_type: str,
        label: str,
        source_id: str,
        *,
        status: str,
    ) -> None:
        node = nodes.setdefault(node_id, {
            "id": node_id,
            "entity_type": entity_type,
            "label": label,
            "status": status,
            "source_ids": [],
        })
        if source_id not in node["source_ids"]:
            node["source_ids"].append(source_id)

    def add_edge(
        source_node: str,
        relation: str,
        target_node: str,
        source_id: str,
        *,
        status: str,
        evidence: dict[str, Any] | None = None,
    ) -> None:
        key = (source_node, relation, target_node, status)
        edge = edges.setdefault(key, {
            "from": source_node,
            "relation": relation,
            "to": target_node,
            "status": status,
            "source_ids": [],
            "evidence": [],
        })
        if source_id not in edge["source_ids"]:
            edge["source_ids"].append(source_id)
        if evidence and evidence not in edge["evidence"]:
            edge["evidence"].append(evidence)

    for source_index, source in enumerate(sources):
        source_id = str(source.get("source_id") or f"source_{source_index + 1}")
        source_sheet = str(source.get("source_sheet") or "")
        node_scope = f"{source_id}#{source_sheet}" if source_sheet else source_id
        profile = source.get("hardware_profile") or {}
        taxonomy = profile.get("taxonomy") or {}
        component_ids: dict[str, str] = {}
        for component in taxonomy.get("detected_components", []):
            component_key = str(component.get("id") or "")
            label = str(component.get("label") or component_key)
            if not component_key:
                continue
            node_id = f"component:{node_scope}:{component_key}"
            entity_type = _ENTITY_TYPES.get(
                str(component.get("category") or ""),
                str(component.get("category") or "hardware_component"),
            )
            component_ids[component_key] = node_id
            add_node(
                node_id,
                entity_type,
                label,
                source_id,
                status="detected_in_source",
            )
        for candidate in taxonomy.get("relationship_candidates", []):
            from_id = component_ids.get(str(candidate.get("from") or ""))
            to_id = component_ids.get(str(candidate.get("to") or ""))
            relation = str(candidate.get("relation") or "related_to")
            if not from_id or not to_id:
                continue
            add_edge(
                from_id,
                relation,
                to_id,
                source_id,
                status="catalog_candidate_not_observed",
            )

        for relationship in profile.get("semantic_relationships", []):
            from_entity = relationship.get("from") or {}
            to_entity = relationship.get("to") or {}
            source_type = str(from_entity.get("type") or "entity")
            target_type = str(to_entity.get("type") or "entity")
            source_label = str(from_entity.get("label") or "").strip()
            target_label = str(to_entity.get("label") or "").strip()
            if not source_label or not target_label:
                continue
            relation = str(relationship.get("relation") or "related_to")
            if relation == "measures" and source_type == "sensor":
                source_node = f"device:{node_scope}:{target_label.casefold()}"
                target_node = (
                    f"sensor:{node_scope}:{target_label.casefold()}:"
                    f"{source_label.casefold()}"
                )
                add_node(
                    source_node,
                    "device",
                    target_label,
                    source_id,
                    status="observed_in_source",
                )
                add_node(
                    target_node,
                    "sensor",
                    source_label,
                    source_id,
                    status="observed_in_source",
                )
                graph_relation = "monitored_by"
            else:
                source_node = (
                    f"{source_type}:{node_scope}:{source_label.casefold()}"
                )
                target_node = (
                    f"{target_type}:{node_scope}:{target_label.casefold()}"
                )
                add_node(
                    source_node,
                    source_type,
                    source_label,
                    source_id,
                    status="observed_in_source",
                )
                add_node(
                    target_node,
                    target_type,
                    target_label,
                    source_id,
                    status="observed_in_source",
                )
                graph_relation = relation
            relationship_evidence = relationship.get("evidence") or {}
            add_edge(
                source_node,
                graph_relation,
                target_node,
                source_id,
                status="observed",
                evidence={
                    "source_row": relationship_evidence.get("source_row"),
                    "source_columns": relationship_evidence.get("columns", []),
                },
            )

    compatibility_labels = {
        "cpu_socket": ("CPU", "cpu"),
        "motherboard_socket": ("Motherboard", "motherboard"),
        "installed_memory_generation": ("Installed memory", "ram"),
        "motherboard_memory_support": ("Motherboard memory support", "motherboard"),
        "gpu_pcie_interface": ("GPU interface", "gpu"),
        "motherboard_pcie_support": ("Motherboard PCIe slot", "motherboard"),
        "psu_capacity": ("PSU capacity", "power_supply"),
        "system_power_requirement": ("System power requirement", "device"),
        "gpu_connector_requirement": ("GPU connector requirement", "gpu"),
        "psu_available_connectors": ("PSU connectors", "power_supply"),
        "motherboard_form_factor": ("Motherboard form factor", "motherboard"),
        "case_supported_form_factor": ("Case form factor support", "case"),
    }
    evidence_by_id = {
        str(item.get("evidence_id")): item
        for item in source_evidence or []
        if item.get("evidence_id")
    }
    for check in compatibility_checks or []:
        references = [
            str(item)
            for item in check.get("evidence_ids", [])
            if str(item) in evidence_by_id
        ]
        if not references:
            continue
        values = check.get("values") or {}
        paired_fields = [
            field
            for field in values
            if field in compatibility_labels and values[field]
        ]
        if len(paired_fields) < 2:
            continue
        first_field, second_field = paired_fields[:2]
        first_label, first_type = compatibility_labels[first_field]
        second_label, second_type = compatibility_labels[second_field]
        first_value = str(values[first_field][0])
        second_value = str(values[second_field][0])
        scope = str(check.get("system_scope") or "unknown")
        first_node = (
            f"assessed:{scope}:{first_field}:{first_value.casefold()}"
        )
        second_node = (
            f"assessed:{scope}:{second_field}:{second_value.casefold()}"
        )
        source_ids = sorted({
            str(evidence_by_id[reference].get("source_id") or "unknown")
            for reference in references
        })
        for source_id in source_ids:
            add_node(
                first_node,
                first_type,
                f"{first_label}: {first_value}",
                source_id,
                status="assessed_specification",
            )
            add_node(
                second_node,
                second_type,
                f"{second_label}: {second_value}",
                source_id,
                status="assessed_specification",
            )
            add_edge(
                first_node,
                "compatible_with",
                second_node,
                source_id,
                status="assessed",
                evidence={
                    "evidence_ids": references,
                    "assessment_status": check.get("status"),
                    "basis": check.get("basis"),
                },
            )

    serialized_nodes = sorted(
        nodes.values(),
        key=lambda item: (item["entity_type"], item["label"].casefold(), item["id"]),
    )
    serialized_edges = sorted(
        edges.values(),
        key=lambda item: (
            item["status"],
            item["relation"],
            item["from"],
            item["to"],
        ),
    )
    relation_counts = Counter(edge["relation"] for edge in serialized_edges)
    result = {
        "schema_version": "1.0.0",
        "output_schema_id": _OUTPUT_SCHEMA["$id"],
        "graph_version": HARDWARE_KNOWLEDGE_GRAPH_VERSION,
        "status": "available" if serialized_nodes else "insufficient_data",
        "node_count": len(serialized_nodes),
        "edge_count": len(serialized_edges),
        "observed_edge_count": sum(
            edge["status"] == "observed" for edge in serialized_edges
        ),
        "assessed_edge_count": sum(
            edge["status"] == "assessed" for edge in serialized_edges
        ),
        "candidate_edge_count": sum(
            edge["status"] == "catalog_candidate_not_observed"
            for edge in serialized_edges
        ),
        "relation_counts": dict(sorted(relation_counts.items())),
        "nodes": serialized_nodes,
        "edges": serialized_edges,
        "policy": (
            "Observed edges come only from explicit source relationships. "
            "Compatibility edges record evaluated paired specifications and "
            "their evidence; taxonomy relationships remain unobserved "
            "candidates. Graph presence does not certify physical installation "
            "or compliance."
        ),
    }
    validation = validate_instance_against_schema(result, _OUTPUT_SCHEMA)
    if not validation["valid"]:
        raise ValueError(
            "Hardware knowledge graph output failed schema validation: "
            f"{validation['errors']}"
        )
    return result
