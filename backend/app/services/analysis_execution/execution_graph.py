from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ExecutionNode:
    node_id: str
    stage: str
    dependencies: tuple[str, ...] = ()
    analyzer_id: str | None = None


@dataclass(frozen=True)
class ExecutionGraph:
    nodes: tuple[ExecutionNode, ...]

    def __post_init__(self) -> None:
        identifiers = [node.node_id for node in self.nodes]
        if len(identifiers) != len(set(identifiers)):
            raise ValueError("Execution graph contains duplicate node IDs.")
        known = set(identifiers)
        for node in self.nodes:
            missing = set(node.dependencies) - known
            if missing:
                raise ValueError(
                    f"Execution node {node.node_id!r} has unknown dependencies: "
                    f"{sorted(missing)}"
                )
        self.topological_order()

    def topological_order(self) -> list[str]:
        nodes = {node.node_id: node for node in self.nodes}
        remaining = {
            node_id: set(node.dependencies)
            for node_id, node in nodes.items()
        }
        order: list[str] = []
        while remaining:
            ready = sorted(
                node_id
                for node_id, dependencies in remaining.items()
                if not dependencies
            )
            if not ready:
                raise ValueError("Execution graph contains a dependency cycle.")
            order.extend(ready)
            for node_id in ready:
                remaining.pop(node_id)
            for dependencies in remaining.values():
                dependencies.difference_update(ready)
        return order

    def as_dicts(self) -> list[dict[str, object]]:
        return [
            {
                "node_id": node.node_id,
                "stage": node.stage,
                "dependencies": list(node.dependencies),
                "analyzer_id": node.analyzer_id,
            }
            for node in self.nodes
        ]
