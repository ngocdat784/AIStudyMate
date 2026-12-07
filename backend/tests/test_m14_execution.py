from __future__ import annotations

from threading import Lock

import pytest

from app.services.analysis_execution.execution_context import ExecutionContext
from app.services.analysis_execution.execution_graph import (
    ExecutionGraph,
    ExecutionNode,
)
from app.services.analysis_execution.execution_recovery import (
    RetryPolicy,
    TransientExecutionError,
)
from app.services.analysis_execution.execution_scheduler import ExecutionScheduler
from app.services.analysis_execution.execution_result import (
    create_analysis_execution_result,
)


def _context() -> ExecutionContext:
    return ExecutionContext.create(
        source_fingerprint="source-digest",
        plan_version="test-1.0.0",
        analyzer_ids=["one", "two"],
    )


def test_scheduler_runs_independent_nodes_and_blocks_failed_dependents() -> None:
    graph = ExecutionGraph((
        ExecutionNode("root", "analyzer"),
        ExecutionNode("dependent", "analyzer", ("root",)),
        ExecutionNode("independent", "analyzer"),
    ))
    ran: list[str] = []
    lock = Lock()

    def fail(_context: ExecutionContext) -> None:
        with lock:
            ran.append("root")
        raise ValueError("invalid input")

    def run_independent(_context: ExecutionContext) -> str:
        with lock:
            ran.append("independent")
        return "ok"

    result = ExecutionScheduler(max_workers=2).execute(
        graph,
        {
            "root": fail,
            "dependent": lambda _context: ran.append("dependent"),
            "independent": run_independent,
        },
        _context(),
    )

    statuses = {
        node["node_id"]: node
        for node in result["execution"]["nodes"]
    }
    assert statuses["root"]["status"] == "failed"
    assert statuses["root"]["attempt_count"] == 1
    assert statuses["dependent"]["status"] == "blocked"
    assert statuses["independent"]["status"] == "completed"
    assert set(ran) == {"root", "independent"}
    assert result["execution"]["status"] == "failed"
    assert result["results"] == {"independent": "ok"}


def test_scheduler_retries_only_transient_errors() -> None:
    graph = ExecutionGraph((ExecutionNode("retryable", "analyzer"),))
    attempts = 0

    def run(_context: ExecutionContext) -> str:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise TransientExecutionError("temporary")
        return "completed"

    result = ExecutionScheduler(
        retry_policy=RetryPolicy(max_attempts=2, base_delay_seconds=0),
    ).execute(graph, {"retryable": run}, _context())

    assert attempts == 2
    assert result["execution"]["nodes"][0]["status"] == "completed"
    assert result["execution"]["nodes"][0]["attempt_count"] == 2
    assert result["results"] == {"retryable": "completed"}


def test_execution_idempotency_key_tracks_source_and_rule_versions() -> None:
    graph = ExecutionGraph((
        ExecutionNode("file_profiling", "profiling"),
        ExecutionNode("analysis_routing", "routing", ("file_profiling",)),
        ExecutionNode("analyzer:cpu", "analyzer", ("analysis_routing",), "cpu"),
    ))
    result_data = {
        "analysis_routing": {
            "routing_rule_version": "1.0.0",
            "registry_version": "1.0.0",
        },
        "specialized_hardware_analysis": {
            "analyzer_versions": {"cpu": "1.3.0"},
            "analyzer_rule_versions": {"cpu": "1.0.0"},
            "execution": {
                "nodes": [{
                    "node_id": "cpu",
                    "status": "completed",
                    "attempt_count": 1,
                }],
            },
        },
    }

    first = create_analysis_execution_result(
        graph,
        source_fingerprint="same-source",
        analyzer_ids=["cpu"],
        result_data=result_data,
    )
    second = create_analysis_execution_result(
        graph,
        source_fingerprint="same-source",
        analyzer_ids=["cpu"],
        result_data=result_data,
    )
    changed_rules = {
        **result_data,
        "specialized_hardware_analysis": {
            **result_data["specialized_hardware_analysis"],
            "analyzer_rule_versions": {"cpu": "1.1.0"},
        },
    }
    third = create_analysis_execution_result(
        graph,
        source_fingerprint="same-source",
        analyzer_ids=["cpu"],
        result_data=changed_rules,
    )

    assert first["idempotency_key"] == second["idempotency_key"]
    assert first["execution_id"] != second["execution_id"]
    assert first["idempotency_key"] != third["idempotency_key"]
    assert first["nodes"][-1]["status"] == "completed"


@pytest.mark.parametrize(
    ("nodes", "error"),
    [
        (
            (
                ExecutionNode("same", "profiling"),
                ExecutionNode("same", "analyzer"),
            ),
            "duplicate node IDs",
        ),
        (
            (ExecutionNode("child", "analyzer", ("missing",)),),
            "unknown dependencies",
        ),
        (
            (
                ExecutionNode("first", "analyzer", ("second",)),
                ExecutionNode("second", "analyzer", ("first",)),
            ),
            "dependency cycle",
        ),
    ],
)
def test_execution_graph_rejects_invalid_dependencies(nodes, error):
    with pytest.raises(ValueError, match=error):
        ExecutionGraph(nodes)


def test_execution_idempotency_is_order_independent_but_tracks_plan_and_source():
    base = ExecutionContext.create(
        source_fingerprint="source-a",
        plan_version="plan-1",
        analyzer_ids=["cpu", "gpu"],
    )
    reordered = ExecutionContext.create(
        source_fingerprint="source-a",
        plan_version="plan-1",
        analyzer_ids=["gpu", "cpu"],
    )
    changed_source = ExecutionContext.create(
        source_fingerprint="source-b",
        plan_version="plan-1",
        analyzer_ids=["cpu", "gpu"],
    )
    changed_plan = ExecutionContext.create(
        source_fingerprint="source-a",
        plan_version="plan-2",
        analyzer_ids=["cpu", "gpu"],
    )

    assert base.idempotency_key == reordered.idempotency_key
    assert base.idempotency_key != changed_source.idempotency_key
    assert base.idempotency_key != changed_plan.idempotency_key
