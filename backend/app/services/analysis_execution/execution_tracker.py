from __future__ import annotations

from datetime import datetime, timezone
from typing import Any


_ALLOWED_TRANSITIONS = {
    "pending": {"running", "blocked"},
    "running": {"completed", "failed", "insufficient_data"},
    "completed": set(),
    "failed": set(),
    "blocked": set(),
    "insufficient_data": set(),
}


class ExecutionTracker:
    def __init__(self, node_ids: list[str]) -> None:
        self._nodes: dict[str, dict[str, Any]] = {
            node_id: {
                "node_id": node_id,
                "status": "pending",
                "attempt_count": 0,
                "started_at": None,
                "completed_at": None,
                "error": None,
            }
            for node_id in node_ids
        }

    def transition(
        self,
        node_id: str,
        status: str,
        *,
        attempt_count: int | None = None,
        error: dict[str, str] | None = None,
    ) -> None:
        if node_id not in self._nodes:
            raise KeyError(f"Unknown execution node: {node_id}")
        current = self._nodes[node_id]["status"]
        if status not in _ALLOWED_TRANSITIONS.get(current, set()):
            raise ValueError(
                f"Invalid execution state transition: {current} -> {status}"
            )
        node = self._nodes[node_id]
        node["status"] = status
        if status == "running":
            node["started_at"] = datetime.now(timezone.utc).isoformat()
        if status in {"completed", "failed", "blocked", "insufficient_data"}:
            node["completed_at"] = datetime.now(timezone.utc).isoformat()
        if attempt_count is not None:
            node["attempt_count"] = attempt_count
        if error is not None:
            node["error"] = error

    def snapshot(self) -> list[dict[str, Any]]:
        return [dict(node) for node in self._nodes.values()]
