from __future__ import annotations

import logging
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import datetime, timezone
from typing import Any, Callable

from app.services.analysis_execution.execution_context import ExecutionContext
from app.services.analysis_execution.execution_graph import ExecutionGraph
from app.services.analysis_execution.execution_recovery import (
    ExecutionAttemptError,
    RetryPolicy,
    run_with_recovery,
)
from app.services.analysis_execution.execution_tracker import ExecutionTracker


logger = logging.getLogger(__name__)
ExecutionRunner = Callable[[ExecutionContext], Any]


class ExecutionScheduler:
    def __init__(
        self,
        *,
        max_workers: int = 4,
        timeout_seconds: float = 120,
        retry_policy: RetryPolicy | None = None,
    ) -> None:
        if max_workers < 1:
            raise ValueError("max_workers must be positive.")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive.")
        self.max_workers = max_workers
        self.timeout_seconds = timeout_seconds
        self.retry_policy = retry_policy or RetryPolicy()

    def execute(
        self,
        graph: ExecutionGraph,
        runners: dict[str, ExecutionRunner],
        context: ExecutionContext,
    ) -> dict[str, Any]:
        nodes = {node.node_id: node for node in graph.nodes}
        if set(runners) != set(nodes):
            raise ValueError("Every execution graph node must have one runner.")
        tracker = ExecutionTracker(list(nodes))
        tracker_snapshot = {
            node["node_id"]: node
            for node in tracker.snapshot()
        }
        results: dict[str, Any] = {}
        pending = set(nodes)
        running: dict[Future[tuple[Any, int]], str] = {}
        executor = ThreadPoolExecutor(max_workers=self.max_workers)

        try:
            while pending or running:
                for node_id in sorted(tuple(pending)):
                    dependencies = nodes[node_id].dependencies
                    if any(
                        tracker_snapshot[dependency]["status"]
                        in {"failed", "blocked"}
                        for dependency in dependencies
                    ):
                        tracker.transition(node_id, "blocked")
                        tracker_snapshot[node_id]["status"] = "blocked"
                        pending.remove(node_id)

                ready = [
                    node_id
                    for node_id in sorted(pending)
                    if all(
                        tracker_snapshot[dependency]["status"] == "completed"
                        for dependency in nodes[node_id].dependencies
                    )
                ]
                for node_id in ready:
                    tracker.transition(node_id, "running")
                    tracker_snapshot[node_id]["status"] = "running"
                    future = executor.submit(
                        run_with_recovery,
                        runners[node_id],
                        context,
                        self.retry_policy,
                    )
                    running[future] = node_id
                    pending.remove(node_id)

                if not running:
                    if pending:
                        raise RuntimeError(
                            "Execution graph cannot make progress."
                        )
                    break

                done, unfinished = wait(
                    running,
                    timeout=self.timeout_seconds,
                    return_when=FIRST_COMPLETED,
                )
                if not done:
                    for future in unfinished:
                        node_id = running.pop(future)
                        future.cancel()
                        tracker.transition(
                            node_id,
                            "failed",
                            attempt_count=1,
                            error={
                                "type": "TimeoutError",
                                "message": (
                                    f"Analyzer exceeded {self.timeout_seconds:g}s."
                                ),
                            },
                        )
                        tracker_snapshot[node_id]["status"] = "failed"
                        logger.error(
                            "Analysis node timed out: execution_id=%s node=%s",
                            context.execution_id,
                            node_id,
                        )
                    continue

                for future in done:
                    node_id = running.pop(future)
                    try:
                        value, attempt_count = future.result()
                    except ExecutionAttemptError as error:
                        tracker.transition(
                            node_id,
                            "failed",
                            attempt_count=error.attempts,
                            error={
                                "type": type(error.cause).__name__,
                                "message": str(error.cause),
                            },
                        )
                        tracker_snapshot[node_id]["status"] = "failed"
                        logger.error(
                            "Analysis node failed: execution_id=%s node=%s",
                            context.execution_id,
                            node_id,
                            exc_info=error.cause,
                        )
                    except Exception as error:
                        tracker.transition(
                            node_id,
                            "failed",
                            attempt_count=1,
                            error={
                                "type": type(error).__name__,
                                "message": str(error),
                            },
                        )
                        tracker_snapshot[node_id]["status"] = "failed"
                        logger.exception(
                            "Analysis node failed: execution_id=%s node=%s",
                            context.execution_id,
                            node_id,
                        )
                    else:
                        results[node_id] = value
                        tracker.transition(
                            node_id,
                            "completed",
                            attempt_count=attempt_count,
                        )
                        tracker_snapshot[node_id]["status"] = "completed"
        finally:
            executor.shutdown(wait=False, cancel_futures=True)

        statuses = [node["status"] for node in tracker.snapshot()]
        completed_at = datetime.now(timezone.utc).isoformat()
        return {
            "execution": {
                "execution_id": context.execution_id,
                "correlation_id": context.correlation_id,
                "idempotency_key": context.idempotency_key,
                "source_fingerprint": context.source_fingerprint,
                "status": (
                    "failed"
                    if "failed" in statuses
                    else "completed_with_warnings"
                    if "blocked" in statuses
                    else "completed"
                ),
                "started_at": context.started_at,
                "completed_at": completed_at,
                "nodes": tracker.snapshot(),
            },
            "results": results,
        }
